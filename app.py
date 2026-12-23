"""Institute Accounts, online version (Render + MongoDB Atlas).
Settings (environment variables): MONGODB_URI, SETUP_CODE. Render provides PORT."""
import json, os, time, hashlib, hmac, secrets, datetime, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http.cookies import SimpleCookie
from pymongo import MongoClient
from pymongo.errors import DuplicateKeyError

HERE = os.path.dirname(os.path.abspath(__file__))
ROLES = ("admin", "income", "expense")
DAYS = 7  # how long a login lasts
FAILS, LOCK = {}, threading.Lock()
db = None


class Err(Exception):
    def __init__(self, msg, code=400):
        self.msg, self.code = msg, code


def now():
    return datetime.datetime.now(datetime.timezone.utc)


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def same(a, b):
    return hmac.compare_digest(a.encode(), b.encode())


def hashpw(pw, salt):
    return hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), 200000).hex()


def new_password(pw):
    if len(str(pw)) < 8:
        raise Err("Password must be at least 8 characters")
    salt = secrets.token_hex(16)
    return {"salt": salt, "hash": hashpw(str(pw), salt)}


def add_user(name, pw, role):
    name = str(name).strip()[:50]
    if not name or role not in ROLES:
        raise Err("Enter a username and a role")
    try:
        db.users.insert_one({"_id": secrets.token_hex(12), "username": name, "key": name.lower(),
                             "role": role, "active": True, **new_password(pw)})
    except DuplicateKeyError:
        raise Err("That username already exists")


def clean_entry(d):
    try:
        date = datetime.date.fromisoformat(str(d.get("date"))).isoformat()
        paise = round(float(d.get("amount")) * 100)
        assert 0 < paise < 10**13
    except Exception:
        raise Err("Enter a valid date and an amount above zero")
    e = {k: str(d.get(k) or "").strip()[:200] for k in ("category", "party", "mode", "ref", "note")}
    if not e["category"]:
        raise Err("Enter a category")
    return {"date": date, "paise": paise, **e}


def public(e):
    out = {k: e.get(k, "") for k in ("type", "date", "category", "party", "mode", "ref", "note", "by")}
    return {"id": e["_id"], "amount": e["paise"] / 100, **out}


def entries_for(user):
    q = {"deleted": False}
    if user["role"] != "admin":  # entry users only ever receive their own entries of their own type
        q.update(user_id=user["_id"], type=user["role"])
    rows = sorted(db.entries.find(q), key=lambda e: (e["date"], e["created"]), reverse=True)
    return [public(e) for e in rows]


def import_entries(rows, admin):
    if not isinstance(rows, list) or not all(isinstance(r, dict) and r.get("type") in ("income", "expense") for r in rows):
        raise Err("Not a valid backup file")
    docs = []
    for r in rows:
        owner = db.users.find_one({"key": str(r.get("by") or "").lower()}) or admin
        docs.append({"_id": str(r.get("id") or secrets.token_hex(12))[:60], "type": r["type"], **clean_entry(r),
                     "user_id": owner["_id"], "by": str(r.get("by") or admin["username"])[:50],
                     "created": now().isoformat(), "deleted": False})
    count = 0
    for doc in docs:
        try:
            db.entries.insert_one(doc)
            count += 1
        except DuplicateKeyError:  # already imported
            pass
    return count


def api(path, d, user):
    """Returns (response, session token to set or None)."""
    if path == "/api/me":
        return {"setup": not db.users.find_one({}),
                "user": user and {"name": user["username"], "role": user["role"]}}, None
    if path == "/api/setup":
        with LOCK:
            if db.users.find_one({}):
                raise Err("Already set up", 403)
            code = os.environ.get("SETUP_CODE", "")
            if len(code) < 8 or not same(str(d.get("code", "")), code):
                time.sleep(2)
                raise Err("Wrong setup code (SETUP_CODE in Render, at least 8 characters)", 403)
            add_user(d.get("username"), d.get("password"), "admin")
        return {}, None
    if path == "/api/login":
        name = str(d.get("username", "")).strip().lower()[:50]
        with LOCK:  # count the try before checking, so parallel guesses are limited too
            recent = [t for t in FAILS.get(name, []) if time.time() - t < 900]
            if len(recent) >= 8:
                raise Err("Too many wrong tries. Wait 15 minutes.", 429)
            FAILS[name] = recent + [time.time()]
        u = db.users.find_one({"key": name, "active": True})
        if not u or not same(u["hash"], hashpw(str(d.get("password", "")), u["salt"])):
            raise Err("Wrong username or password", 401)
        FAILS.pop(name, None)
        token = secrets.token_urlsafe(32)
        db.sessions.insert_one({"_id": digest(token), "user_id": u["_id"],
                                "expires": now() + datetime.timedelta(days=DAYS)})
        return {}, token
    if not user:
        raise Err("Please log in", 401)
    role = user["role"]
    if path == "/api/entries":
        return {"entries": entries_for(user)}, None
    if path == "/api/add":
        kind = role if role != "admin" else d.get("type")
        if kind not in ("income", "expense"):
            raise Err("Choose a type")
        db.entries.insert_one({"_id": secrets.token_hex(12), "type": kind, **clean_entry(d), "user_id": user["_id"],
                               "by": user["username"], "created": now().isoformat(), "deleted": False})
        return {}, None
    if path == "/api/password":
        if not same(user["hash"], hashpw(str(d.get("old", "")), user["salt"])):
            raise Err("Current password is wrong")
        db.users.update_one({"_id": user["_id"]}, {"$set": new_password(d.get("new", ""))})
        return {}, None
    if role != "admin":
        raise Err("Only the admin can do this", 403)
    if path == "/api/edit":
        if d.get("type") not in ("income", "expense"):
            raise Err("Choose a type")
        db.entries.update_one({"_id": str(d.get("id"))}, {"$set": {"type": d["type"], **clean_entry(d)}})
    elif path == "/api/delete":
        db.entries.update_one({"_id": str(d.get("id"))}, {"$set": {"deleted": True}})
    elif path == "/api/users":
        return {"users": [{"id": u["_id"], "username": u["username"], "role": u["role"], "active": u["active"]}
                          for u in db.users.find({})]}, None
    elif path == "/api/user_add":
        add_user(d.get("username"), d.get("password"), d.get("role"))
    elif path == "/api/user_update":
        uid = str(d.get("id"))
        if uid == user["_id"]:
            raise Err("Use 'Change password' for your own account")
        change = new_password(d["password"]) if "password" in d else {}
        if "active" in d:
            change["active"] = bool(d["active"])
        if change:
            db.users.update_one({"_id": uid}, {"$set": change})
            db.sessions.delete_many({"user_id": uid})
    elif path == "/api/import":
        return {"count": import_entries(d.get("entries"), user)}, None
    else:
        raise Err("Not found", 404)
    return {}, None


def current_user(token):
    s = token and db.sessions.find_one({"_id": digest(token)})
    if not s or s["expires"].replace(tzinfo=datetime.timezone.utc) < now():
        return None
    return db.users.find_one({"_id": s["user_id"], "active": True})


class Handler(BaseHTTPRequestHandler):
    timeout = 30

    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json", cookie=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Strict-Transport-Security", "max-age=31536000")
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(body)

    def cookie(self, value, age):
        # Secure = sent over HTTPS only (Render sets RENDER=true)
        secure = "; Secure" if os.environ.get("RENDER") else ""
        return f"sid={value}; Max-Age={age}; HttpOnly; SameSite=Strict; Path=/{secure}"

    def do_GET(self):
        if self.path != "/":
            return self.send(404, b"Not found", "text/plain")
        with open(os.path.join(HERE, "index.html"), "rb") as f:
            self.send(200, f.read(), "text/html; charset=utf-8")

    do_HEAD = lambda self: (self.send_response(200), self.end_headers())

    def do_POST(self):
        try:
            if not self.headers.get("Content-Type", "").startswith("application/json"):
                raise Err("Bad request")
            n = int(self.headers.get("Content-Length", 0))
            if not 0 <= n <= 5_000_000:
                raise Err("File too large")
            c = SimpleCookie(self.headers.get("Cookie", ""))
            token = c["sid"].value if "sid" in c else ""
            user = current_user(token)
            if n > 10_000 and not (user and user["role"] == "admin"):
                raise Err("Too large")
            d = json.loads(self.rfile.read(n) or b"{}")
            if not isinstance(d, dict):
                raise Err("Bad request")
            if self.path == "/api/logout":
                db.sessions.delete_many({"_id": digest(token)})
                return self.send(200, b"{}", cookie=self.cookie("", 0))
            out, new = api(self.path, d, user)
            self.send(200, json.dumps(out).encode(), cookie=new and self.cookie(new, DAYS * 86400))
        except Err as e:
            self.send(e.code, json.dumps({"error": e.msg}).encode())
        except Exception as e:
            print("Error:", type(e).__name__, e, flush=True)
            self.send(500, b'{"error":"Server problem. Try again."}')


if __name__ == "__main__":
    uri = os.environ.get("MONGODB_URI")
    if not uri:
        raise SystemExit("Set the MONGODB_URI environment variable")
    db = MongoClient(uri, serverSelectionTimeoutMS=10000)["institute_accounts"]
    db.users.create_index("key", unique=True)
    db.sessions.create_index("expires", expireAfterSeconds=0)
    port = int(os.environ.get("PORT", 10000))
    print("Listening on port", port, flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
