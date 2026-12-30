"""MrGenius PANEL - Xray (VLESS + Reality) user manager."""
import io, json, os, re, secrets, sqlite3, subprocess, threading, time, uuid, base64
from pathlib import Path
from urllib.parse import quote, urlencode
from urllib.request import urlopen
import qrcode, qrcode.image.svg, uvicorn

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, PlainTextResponse, Response
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel, Field

BASE = Path(__file__).parent
cfg = json.loads((BASE / "settings.json").read_text())
XRAY_CONFIG = Path("/usr/local/etc/xray/config.json")
API = "127.0.0.1:10085"
GB = 1024 ** 3
lock = threading.RLock()
applied = {}  # server host -> users loaded into its Xray
node_state = {}
SSH = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=6', '-o', 'StrictHostKeyChecking=accept-new']


def db():
    c = sqlite3.connect(BASE / "panel.db")
    c.row_factory = sqlite3.Row
    return c


def query(sql, args=()):
    c = db()
    try:
        with c:
            return c.execute(sql, args).fetchall()
    finally:
        c.close()


query("""CREATE TABLE IF NOT EXISTS users(
    id INTEGER PRIMARY KEY, name TEXT UNIQUE, uuid TEXT, token TEXT UNIQUE,
    quota INTEGER, used INTEGER DEFAULT 0, expires INTEGER, enabled INTEGER DEFAULT 1)""")


def status(u):
    if not u["enabled"]:
        return "disabled"
    if u["expires"] and u["expires"] < time.time():
        return "expired"
    if u["quota"] and u["used"] >= u["quota"]:
        return "limited"
    return "active"


query("CREATE TABLE IF NOT EXISTS nodes(id INTEGER PRIMARY KEY, name TEXT UNIQUE, host TEXT UNIQUE)")


def servers():
    return [("Main", cfg["host"], None)] + [(n["name"], n["host"], n["host"]) for n in query("SELECT * FROM nodes")]


def run(node, args, data=None):
    cmd = SSH + [f"root@{node}", " ".join(args)] if node else args
    return subprocess.run(cmd, input=data, capture_output=True, text=True, timeout=30, check=True).stdout


def collect_usage():
    for _, host, node in servers():
        try:
            out = run(node, ["xray", "api", "statsquery", f"--server={API}", "-reset"])
            for s in json.loads(out or "{}").get("stat", []):
                p = s["name"].split(">>>")
                if p[0] == "user":
                    query("UPDATE users SET used = used + ? WHERE name = ?", (int(s.get("value", 0)), p[1]))
            node_state[host] = True
        except Exception:
            node_state[host] = False


def build_config(users):
    reality = {"network": "tcp", "security": "reality", "realitySettings": {
        "dest": cfg["sni"] + ":443", "serverNames": [cfg["sni"]],
        "privateKey": cfg["private_key"], "shortIds": [cfg["short_id"]]}}

    def inbound(tag, port, proto, clients, stream=None, **extra):
        d = {"tag": tag, "port": port, "protocol": proto, "settings": {"clients": clients, **extra}}
        if stream:
            d["streamSettings"] = stream
        return d

    return {
        "log": {"loglevel": "warning"},
        "api": {"tag": "api", "listen": API, "services": ["StatsService"]},
        "stats": {},
        "policy": {"levels": {"0": {"statsUserUplink": True, "statsUserDownlink": True}}},
        "inbounds": [
            inbound("vless", cfg["port"], "vless", [{"id": i, "email": n, "flow": "xtls-rprx-vision"} for n, i in users], reality, decryption="none"),
            inbound("trojan", 8444, "trojan", [{"password": i, "email": n} for n, i in users], reality),
            inbound("vmess", 8080, "vmess", [{"id": i, "email": n} for n, i in users], {"network": "ws", "wsSettings": {"path": "/mg"}}),
            inbound("ss", 8388, "shadowsocks", [{"password": i, "method": "chacha20-ietf-poly1305", "email": n} for n, i in users], network="tcp,udp"),
        ],
        "outbounds": [{"protocol": "freedom"}],
    }


def sync():
    with lock:
        collect_usage()
        users = [(u["name"], u["uuid"]) for u in query("SELECT * FROM users ORDER BY id") if status(u) == "active"]
        for name, host, node in servers():
            if applied.get(host) == users:
                continue
            try:
                text = json.dumps(build_config(users))
                if node:
                    run(node, [f"cat > {XRAY_CONFIG} && chmod 644 {XRAY_CONFIG} && systemctl restart xray"], text)
                else:
                    XRAY_CONFIG.write_text(text)
                    XRAY_CONFIG.chmod(0o644)
                    run(None, ["systemctl", "restart", "xray"])
                applied[host] = users
            except Exception as e:
                node_state[host] = False
                print("sync failed:", name, type(e).__name__, flush=True)


def worker():
    while True:
        try:
            sync()
        except Exception as e:
            print("sync error:", e, flush=True)
        time.sleep(20)


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
sub_app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
basic = HTTPBasic()


def admin(request: Request, c: HTTPBasicCredentials = Depends(basic), x_panel: str = Header(default="")):
    ok_user = secrets.compare_digest(c.username.encode(), cfg["admin_user"].encode())
    ok_pass = secrets.compare_digest(c.password.encode(), cfg["admin_pass"].encode())
    if not (ok_user and ok_pass):
        time.sleep(1)
        raise HTTPException(401, headers={"WWW-Authenticate": "Basic"})
    if request.method != "GET" and x_panel != "1":
        raise HTTPException(403)


def links(u):
    out = []
    for name, host, _ in servers():
        tag = quote(f"MG-{name}-{u['name']}")
        r = urlencode({"security": "reality", "sni": cfg["sni"], "fp": "chrome", "pbk": cfg["public_key"], "sid": cfg["short_id"], "type": "tcp"})
        vm = {"v": "2", "ps": f"MG-{name}-{u['name']}-vmess", "add": host, "port": "8080", "id": u["uuid"], "aid": "0", "net": "ws", "path": "/mg", "tls": ""}
        ss = base64.urlsafe_b64encode(f"chacha20-ietf-poly1305:{u['uuid']}".encode()).decode().rstrip("=")
        out += [f"vless://{u['uuid']}@{host}:{cfg['port']}?encryption=none&flow=xtls-rprx-vision&{r}#{tag}-vless",
                f"trojan://{u['uuid']}@{host}:8444?{r}#{tag}-trojan",
                "vmess://" + base64.b64encode(json.dumps(vm).encode()).decode(),
                f"ss://{ss}@{host}:8388#{tag}-ss"]
    return out


def sub_url(u):
    return f"{cfg['sub_base']}/sub/{u['token']}"


class NewUser(BaseModel):
    name: str
    gb: float = Field(0, ge=0, le=100000)
    days: int = Field(0, ge=0, le=3650)


def create(n: NewUser):
    if not re.fullmatch(r"[A-Za-z0-9_-]{2,32}", n.name):
        raise HTTPException(400, "نام باید ۲ تا ۳۲ حرف انگلیسی، عدد، _ یا - باشد")
    try:
        query("INSERT INTO users(name,uuid,token,quota,expires) VALUES(?,?,?,?,?)",
              (n.name, str(uuid.uuid4()), secrets.token_urlsafe(24), int(n.gb * GB),
               int(time.time()) + n.days * 86400 if n.days else 0))
    except sqlite3.IntegrityError:
        raise HTTPException(409, "این نام قبلاً ساخته شده")


@app.get("/", dependencies=[Depends(admin)])
def index():
    return FileResponse(BASE / "index.html")


@app.get("/api/data", dependencies=[Depends(admin)])
def data():
    return {"users": [{"id": u["id"], "name": u["name"], "used": u["used"], "quota": u["quota"], "expires": u["expires"],
                       "status": status(u), "links": links(u), "sub": sub_url(u)} for u in query("SELECT * FROM users ORDER BY id DESC")],
            "nodes": [{"id": n["id"], "name": n["name"], "host": n["host"], "up": node_state.get(n["host"])} for n in query("SELECT * FROM nodes")]}


@app.post("/api/users", dependencies=[Depends(admin)])
def add(n: NewUser):
    create(n)
    return {"ok": True}


@app.post("/api/users/{uid}/{action}", dependencies=[Depends(admin)])
def act(uid: int, action: str):
    sqls = {"toggle": "UPDATE users SET enabled = 1 - enabled WHERE id=?",
            "reset": "UPDATE users SET used = 0 WHERE id=?",
            "renew": f"UPDATE users SET expires = CASE WHEN expires=0 THEN 0 ELSE max(expires, {int(time.time())}) + 2592000 END WHERE id=?",
            "delete": "DELETE FROM users WHERE id=?"}
    if action not in sqls:
        raise HTTPException(404)
    with lock:
        collect_usage()
        query(sqls[action], (uid,))
    return {"ok": True}


@app.get("/api/users/{uid}/qr", dependencies=[Depends(admin)])
def qr(uid: int):
    rows = query("SELECT * FROM users WHERE id=?", (uid,))
    if not rows:
        raise HTTPException(404)
    buf = io.BytesIO()
    qrcode.make(sub_url(rows[0]), image_factory=qrcode.image.svg.SvgPathImage).save(buf)
    return Response(buf.getvalue(), media_type="image/svg+xml")


class NewNode(BaseModel):
    name: str = Field(pattern=r"^[A-Za-z0-9_-]{2,24}$")
    host: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9.-]{2,100}$")


@app.post("/api/nodes", dependencies=[Depends(admin)])
def add_node(n: NewNode):
    try:
        query("INSERT INTO nodes(name,host) VALUES(?,?)", (n.name, n.host))
    except sqlite3.IntegrityError:
        raise HTTPException(409, "این سرور قبلاً اضافه شده")
    return {"ok": True}


@app.post("/api/nodes/{nid}/delete", dependencies=[Depends(admin)])
def del_node(nid: int):
    with lock:
        for n in query("SELECT * FROM nodes WHERE id=?", (nid,)):
            try:
                run(n["host"], ["systemctl", "stop", "xray"])
            except Exception:
                pass
            applied.pop(n["host"], None)
        query("DELETE FROM nodes WHERE id=?", (nid,))
    return {"ok": True}


@sub_app.get("/sub/{token}")
def sub(token: str):
    rows = query("SELECT * FROM users WHERE token=?", (token,))
    if not rows or status(rows[0]) != "active":
        raise HTTPException(404)
    u = rows[0]
    info = f"upload=0; download={u['used']}; total={u['quota']}; expire={u['expires']}"
    return PlainTextResponse(base64.b64encode("\n".join(links(u)).encode()).decode(),
                             headers={"subscription-userinfo": info, "profile-update-interval": "6"})


def command(text):
    cmd, *args = text.split()
    if cmd == "/add" and len(args) == 3:
        create(NewUser(name=args[0], gb=args[1], days=args[2]))
        cmd, args = "/link", args[:1]
    if cmd == "/list":
        return "\n".join(f"{u['name']}: {status(u)}, {u['used']/GB:.2f} GB" for u in query("SELECT * FROM users")) or "کاربری نیست"
    if cmd in ("/link", "/del") and args:
        rows = query("SELECT * FROM users WHERE name=?", (args[0],))
        if not rows:
            return "پیدا نشد"
        if cmd == "/link":
            return sub_url(rows[0])
        act(rows[0]["id"], "delete")
        return "حذف شد"
    return "/list\n/add name gb days\n/link name\n/del name"


def bot():
    base, offset = f"https://api.telegram.org/bot{cfg['tg_token']}/", 0
    while True:
        try:
            res = json.load(urlopen(base + "getUpdates?" + urlencode({"timeout": 30, "offset": offset}), timeout=40))
            for up in res["result"]:
                offset = up["update_id"] + 1
                m = up.get("message", {})
                if str(m.get("chat", {}).get("id")) != str(cfg["tg_admin"]) or not m.get("text"):
                    continue
                try:
                    reply = command(m["text"])
                except Exception as e:
                    reply = getattr(e, "detail", "دستور نامعتبر")
                urlopen(base + "sendMessage", urlencode({"chat_id": cfg["tg_admin"], "text": reply[:4000]}).encode(), timeout=20)
        except Exception as e:
            print("bot error:", type(e).__name__, flush=True)
            time.sleep(10)


if __name__ == "__main__":
    tls = {"ssl_certfile": cfg["cert"], "ssl_keyfile": cfg["key"]} if cfg.get("cert") else {}
    threading.Thread(target=worker, daemon=True).start()
    if cfg.get("tg_token"):
        threading.Thread(target=bot, daemon=True).start()
    threading.Thread(target=uvicorn.run, args=(sub_app,), kwargs={"host": "0.0.0.0", "port": 2096, **tls}, daemon=True).start()
    uvicorn.run(app, host="0.0.0.0" if tls else "127.0.0.1", port=8443 if tls else 8000, **tls)
