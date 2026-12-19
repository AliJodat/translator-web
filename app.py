#!/usr/bin/env python3
"""مترجم هوشمند - بک‌اند وب (فقط کتابخانه‌های استاندارد پایتون)"""
import hmac, json, os, re, sqlite3, threading, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8765"))
DATA_DIR = os.environ.get("DATA_DIR", os.path.join(os.path.dirname(os.path.abspath(__file__)), "data"))
ADMIN_TOKEN = os.environ.get("ADMIN_TOKEN", "")
MAX_CHARS, MAX_LINES, LEARN_CAP = 5000, 200, 40
# موتورهای ترجمه به ترتیب اولویت: google, mymemory, libretranslate  (مثال: ENGINES=libretranslate,mymemory)
ENGINES = [e.strip().lower() for e in os.environ.get("ENGINES", "google").split(",") if e.strip()]
LIBRE_URL = os.environ.get("LIBRE_URL", "http://127.0.0.1:5000").rstrip("/")
LIBRE_KEY = os.environ.get("LIBRE_KEY", "")
MYMEMORY_EMAIL = os.environ.get("MYMEMORY_EMAIL", "")   # با ایمیل، سهمیه‌ی روزانه ۱۰ برابر می‌شه
# سقف تعداد ردیف‌های حافظه‌ی دائمی (برای هر جدول)؛ بعد از پر شدن، ترجمه همچنان کار می‌کند ولی چیز جدیدی ذخیره نمی‌شود
MAX_ROWS = int(os.environ.get("MAX_ROWS", "200000"))

DEFAULT_TERMS = """mirror docker git github python npm pip api server repo commit branch cache token
framework backend frontend database debug build deploy proxy firewall""".split()
WORD = r"[^\W\d_]+(?:['’][^\W\d_]+)?"
FA_PUNCT = {",": "،", "?": "؟", ";": "؛"}

# ---------------- پایگاه داده ----------------
os.makedirs(DATA_DIR, exist_ok=True)
db = sqlite3.connect(os.path.join(DATA_DIR, "translator.db"), check_same_thread=False)
db.execute("PRAGMA journal_mode=WAL")
db.executescript("""
CREATE TABLE IF NOT EXISTS words(k TEXT PRIMARY KEY, t TEXT NOT NULL, alt TEXT NOT NULL DEFAULT '[]');
CREATE TABLE IF NOT EXISTS sentences(k TEXT PRIMARY KEY, tr TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS terms(term TEXT PRIMARY KEY);
""")
dblock = threading.Lock()
if not db.execute("SELECT 1 FROM terms LIMIT 1").fetchone():
    db.executemany("INSERT OR IGNORE INTO terms VALUES (?)", [(t,) for t in DEFAULT_TERMS])
    db.commit()

def one(sql, args=()):
    with dblock:
        return db.execute(sql, args).fetchone()

def run(sql, args=()):
    with dblock:
        db.execute(sql, args)
        db.commit()

terms = []
def reload_terms():
    global terms
    with dblock:
        rows = db.execute("SELECT term FROM terms").fetchall()
    terms = sorted({r[0] for r in rows}, key=len, reverse=True)
reload_terms()

# ---------------- موتور ترجمه ----------------
def detect(text):
    fa = len(re.findall(r"[\u0600-\u06FF]", text))
    en = len(re.findall(r"[A-Za-z]", text))
    return ("fa", "en") if fa > en else ("en", "fa")

def protect_pattern():
    prot = [r"`[^`]*`", r"https?://\S+"]
    if terms:
        prot.append(r"(?<![^\W_])(?:" + "|".join(map(re.escape, terms)) + r")(?![^\W_])")
    return "|".join(prot)

def protect(text):
    saved = []
    def rep(m):
        saved.append(m.group(0))
        return f"QQ{len(saved)-1}QQ"
    return re.sub(protect_pattern(), rep, text, flags=re.I), saved

def restore(text, saved):
    for i, orig in enumerate(saved):
        text = re.sub(rf"QQ\s?{i}\s?QQ", lambda m: orig, text, flags=re.I)
    return text

def google_raw(text, sl, tl, with_dict=False):
    url = ("https://translate.googleapis.com/translate_a/single?client=gtx&dt=t"
           + ("&dt=bd" if with_dict else "") + f"&sl={sl}&tl={tl}&q=" + urllib.parse.quote(text))
    return http_json(url)

def http_json(url, body=None, timeout=12):
    headers = {"User-Agent": "Mozilla/5.0"}
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, headers=headers)
    last = None
    for _ in range(2):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:
            last = e
    raise last

def eng_google(text, sl, tl):
    data = google_raw(text, sl, tl)
    return "".join(p[0] for p in data[0] if p[0]).strip()

def eng_mymemory(text, sl, tl):
    url = ("https://api.mymemory.translated.net/get?q=" + urllib.parse.quote(text)
           + f"&langpair={sl}|{tl}" + (("&de=" + urllib.parse.quote(MYMEMORY_EMAIL)) if MYMEMORY_EMAIL else ""))
    d = http_json(url)
    t = (d.get("responseData") or {}).get("translatedText", "")
    if str(d.get("responseStatus")) != "200" or not t or "MYMEMORY WARNING" in t.upper():
        raise RuntimeError(str(d.get("responseDetails") or "mymemory failed")[:100])
    return t.strip()

def eng_libre(text, sl, tl):
    body = {"q": text, "source": sl, "target": tl, "format": "text"}
    if LIBRE_KEY:
        body["api_key"] = LIBRE_KEY
    d = http_json(LIBRE_URL + "/translate", body, timeout=30)
    return str(d["translatedText"]).strip()

# نام موتور: (تابع، حداکثر حجم هر درخواست به بایت)
ENGINE_FUNCS = {"google": (eng_google, 2400), "mymemory": (eng_mymemory, 450), "libretranslate": (eng_libre, 4000)}
_ctx = threading.local()      # _ctx.fallback: آیا نتیجه از موتور غیر اصلی اومده؟ (در کش دائمی ذخیره نمی‌شه)
down = {}                     # موتورهای خراب، تا چند ثانیه کنار گذاشته می‌شن

def hard_split(s, limit):
    if len(s.encode()) <= limit:
        return [s]
    out, cur = [], ""
    for w in s.split(" "):
        if cur and len((cur + " " + w).encode()) > limit:
            out.append(cur); cur = w
        else:
            cur = (cur + " " + w).strip()
    if cur:
        out.append(cur)
    return out

def chunk_text(text, limit):
    if len(text.encode()) <= limit:
        return [text]
    parts, cur = [], ""
    for s in re.split(r"(?<=[.!?؟])\s+", text):
        for piece in hard_split(s, limit):
            if cur and len((cur + " " + piece).encode()) > limit:
                parts.append(cur); cur = piece
            else:
                cur = (cur + " " + piece).strip()
    if cur:
        parts.append(cur)
    return parts

def engine_translate(text, sl, tl):
    """ترجمه با اولین موتور سالم از لیست ENGINES"""
    names = [n for n in ENGINES if n in ENGINE_FUNCS]
    if not names:
        raise RuntimeError("هیچ موتور معتبری در ENGINES تنظیم نشده")
    now = time.time()
    ordered = [n for n in names if down.get(n, 0) <= now] or names
    last = None
    for n in ordered:
        fn, limit = ENGINE_FUNCS[n]
        try:
            r = " ".join(fn(c, sl, tl) for c in chunk_text(text, limit)).strip()
            if not r:
                raise RuntimeError("empty")
            if n != names[0]:
                _ctx.fallback = True
            return r
        except Exception as e:
            last = e
            down[n] = time.time() + 30
    raise last

def translate_chunked(text, sl, tl):
    return engine_translate(text, sl, tl)

def wkey(w, sl, tl): return f"{sl}>{tl}|{w.lower()}"
def skey(s, sl, tl): return f"{sl}>{tl}|{' '.join(s.lower().split())}"

def get_entry(w, sl, tl):
    r = one("SELECT t, alt FROM words WHERE k=?", (wkey(w, sl, tl),))
    return {"t": r[0], "alt": json.loads(r[1])} if r else None

row_counts = {"words": one("SELECT COUNT(*) FROM words")[0],
              "sentences": one("SELECT COUNT(*) FROM sentences")[0]}

def upsert(table, key, values, force=False):
    """درج/جایگزینی با رعایت سقف MAX_ROWS. force=True (اصلاح دستی ادمین) سقف را نادیده می‌گیرد."""
    with dblock:
        exists = db.execute(f"SELECT 1 FROM {table} WHERE k=?", (key,)).fetchone() is not None
        if not exists and not force and row_counts[table] >= MAX_ROWS:
            return False
        marks = ",".join("?" * (len(values) + 1))
        db.execute(f"INSERT OR REPLACE INTO {table} VALUES ({marks})", (key, *values))
        db.commit()
        if not exists:
            row_counts[table] += 1
        return True

def put_entry(w, sl, tl, e, force=False):
    return upsert("words", wkey(w, sl, tl), (e["t"], json.dumps(e["alt"], ensure_ascii=False)), force)

def get_sentence(k):
    r = one("SELECT tr FROM sentences WHERE k=?", (k,))
    return r[0] if r else None

def put_sentence(k, tr, force=False):
    return upsert("sentences", k, (tr,), force)

def fetch_word(w, sl, tl):
    if ENGINES and ENGINES[0] == "google" and down.get("google", 0) <= time.time():
        try:
            data = google_raw(w, sl, tl, with_dict=True)
            t = "".join(p[0] for p in data[0] if p[0]).strip()
            alt = []
            if len(data) > 1 and data[1]:
                for pos in data[1]:
                    for x in pos[1][:5]:
                        if x != t and x not in alt:
                            alt.append(x)
            return {"t": t, "alt": alt[:8]}
        except Exception:
            down["google"] = time.time() + 30
    return {"t": engine_translate(w, sl, tl), "alt": []}

def tokenize(text):
    pat = re.compile(r"(?P<p>" + protect_pattern() + r")|(?P<w>" + WORD + r")|(?P<o>.)", re.I | re.S)
    return [(m.lastgroup, m.group(0)) for m in pat.finditer(text)]

def wordwise(seg, sl, tl):
    """حالت اضطراری بدون اینترنت: ترجمه‌ی کلمه‌به‌کلمه از دیکشنری"""
    out = []
    for kind, tok in tokenize(seg):
        if kind == "w":
            e = get_entry(tok, sl, tl)
            out.append(e["t"] if e else tok)
        elif kind == "o" and tl == "fa":
            out.append(FA_PUNCT.get(tok, tok))
        else:
            out.append(tok)
    return "".join(out)

def translate_line(line, sl, tl):
    prot, saved = protect(line)
    if not re.sub(r"QQ\d+QQ|\W", "", prot):
        return line
    tr = translate_chunked(prot, sl, tl)
    if all(re.search(rf"QQ\s?{i}\s?QQ", tr, re.I) for i in range(len(saved))):
        return restore(tr, saved)
    out = []   # شانس دوم: ترجمه‌ی تکه‌های بین عبارات تخصصی
    for i, p in enumerate(re.split("(" + protect_pattern() + ")", line, flags=re.I)):
        if i % 2 or not re.search(r"\w", p):
            out.append(p)
        else:
            lead = p[:len(p) - len(p.lstrip())]
            trail = p[len(p.rstrip()):]
            out.append(lead + translate_chunked(p.strip(), sl, tl) + trail)
    return "".join(out)

session = {}              # حافظه‌ی موقت پیش‌نمایش (فقط در RAM)
slock = threading.Lock()

def translate_text(text, sl, tl, commit):
    """commit=True: ذخیره‌ی دائمی (یادگیری). False: پیش‌نمایش زنده"""
    stats = {"cached": 0, "new": 0, "offline": 0}
    text = text.strip()
    toks = tokenize(text)
    if len(toks) == 1 and toks[0][0] == "w":          # کلمه‌ی تکی → با معانی دیگر
        e = get_entry(text, sl, tl)
        if e:
            stats["cached"] += 1
        else:
            try:
                _ctx.fallback = False
                e = fetch_word(text.lower(), sl, tl)
                stats["new"] += 1
                if commit and not _ctx.fallback:
                    put_entry(text, sl, tl, e)
            except Exception:
                stats["offline"] += 1
                return text, stats, []
        return e["t"], stats, e.get("alt", [])

    def do(line):
        if not line.strip():
            return ""
        k = skey(line, sl, tl)
        hit = get_sentence(k)
        if hit is None:
            with slock:
                hit = session.get(k)
            if hit is not None and commit:
                put_sentence(k, hit)
        if hit is not None:
            stats["cached"] += 1
            return hit
        try:
            _ctx.fallback = False
            tr = translate_line(line.strip(), sl, tl)
            if commit and not _ctx.fallback:
                put_sentence(k, tr)
            elif not _ctx.fallback:
                with slock:
                    if len(session) > 5000:
                        session.clear()
                    session[k] = tr
            stats["new"] += 1
            return tr
        except Exception:
            stats["offline"] += 1
            return wordwise(line, sl, tl)

    with ThreadPoolExecutor(max_workers=4) as ex:
        res = list(ex.map(do, text.split("\n")))
    return "\n".join(res), stats, []

learn_sem = threading.Semaphore(2)
def learn_bg(text, sl, tl):
    """یادگیری کلمه‌های جدید در پس‌زمینه"""
    if not learn_sem.acquire(blocking=False):
        return
    def job():
        try:
            ws = []
            for k, t in tokenize(text):
                w = t.lower()
                if k == "w" and w not in ws and get_entry(w, sl, tl) is None:
                    ws.append(w)
            def fetch(w):
                try:
                    _ctx.fallback = False
                    e = fetch_word(w, sl, tl)
                    return w, (None if _ctx.fallback else e)
                except Exception:
                    return w, None
            with ThreadPoolExecutor(max_workers=6) as ex:
                for w, e in ex.map(fetch, ws[:LEARN_CAP]):
                    if e:
                        put_entry(w, sl, tl, e)
        finally:
            learn_sem.release()
    threading.Thread(target=job, daemon=True).start()

# ---------------- محدودیت درخواست ----------------
hits, rlock = {}, threading.Lock()
def allow(ip, kind, limit, window=60):
    now = time.time()
    with rlock:
        lst = [t for t in hits.get((ip, kind), []) if now - t < window]
        ok = len(lst) < limit
        if ok:
            lst.append(now)
        hits[(ip, kind)] = lst
        if len(hits) > 20000:
            hits.clear()
        return ok

def client_ip(peer, headers):
    """X-Real-IP فقط وقتی معتبر است که اتصال از خود سرور (Nginx) آمده باشد؛ وگرنه کلاینت می‌تواند جعلش کند"""
    if peer in ("127.0.0.1", "::1"):
        return headers.get("X-Real-IP") or peer
    return peer

# ---------------- سرور HTTP ----------------
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def send_json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def ip(self): return client_ip(self.client_address[0], self.headers)

    def is_admin(self):
        return bool(ADMIN_TOKEN) and hmac.compare_digest(self.headers.get("X-Admin-Token", ""), ADMIN_TOKEN)

    def read_body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 65536:
            raise ValueError("too big")
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        p = self.path.split("?")[0]
        if p == "/api/health":
            return self.send_json(200, {"ok": True})
        if p == "/api/stats":
            return self.send_json(200, {"words": one("SELECT COUNT(*) FROM words")[0],
                                        "sentences": one("SELECT COUNT(*) FROM sentences")[0],
                                        "terms": len(terms)})
        if p == "/api/terms":
            return self.send_json(200, {"terms": sorted(terms, key=str.lower)})
        if p == "/api/selftest":      # فقط از خود سرور (curl محلی) یا با توکن ادمین
            local = self.client_address[0] == "127.0.0.1" and "X-Real-IP" not in self.headers
            if not (local or self.is_admin()):
                return self.send_json(403, {"error": "forbidden"})
            res = {}
            for n, (fn, _) in ENGINE_FUNCS.items():
                t0 = time.time()
                try:
                    r = fn("hello", "en", "fa")
                    res[n] = {"ok": True, "sample": r, "ms": int((time.time() - t0) * 1000)}
                except Exception as e:
                    res[n] = {"ok": False, "error": f"{type(e).__name__}: {str(e)[:100]}"}
            return self.send_json(200, {"enabled": ENGINES, "results": res})
        self.send_json(404, {"error": "not found"})

    def do_POST(self):
        p = self.path.split("?")[0]
        try:
            d = self.read_body()
        except Exception:
            return self.send_json(400, {"error": "درخواست نامعتبر"})
        try:
            if p == "/api/translate": return self.translate(d)
            if p == "/api/auth":      return self.send_json(200 if self.is_admin() else 403, {"ok": self.is_admin()})
            if p == "/api/terms":     return self.edit_terms(d)
            if p == "/api/fix":       return self.fix(d)
        except Exception:
            return self.send_json(500, {"error": "خطای داخلی سرور"})
        self.send_json(404, {"error": "not found"})

    def translate(self, d):
        text = str(d.get("text", "")).strip()
        if not text:
            return self.send_json(200, {"result": "", "alt": [], "stats": {}})
        if len(text) > MAX_CHARS or text.count("\n") > MAX_LINES:
            return self.send_json(413, {"error": f"متن بیش از حد طولانی است (حداکثر {MAX_CHARS} کاراکتر)"})
        commit = d.get("commit", True) is not False
        if not allow(self.ip(), "c" if commit else "p", 30 if commit else 120):
            return self.send_json(429, {"error": "تعداد درخواست‌ها زیاد است؛ کمی صبر کنید"})
        mode = d.get("mode", "auto")
        sl, tl = detect(text) if mode == "auto" else (("en", "fa") if mode == "en-fa" else ("fa", "en"))
        res, stats, alt = translate_text(text, sl, tl, commit)
        if commit and not stats["offline"]:
            learn_bg(text, sl, tl)
        self.send_json(200, {"result": res, "sl": sl, "tl": tl, "alt": alt, "stats": stats, "committed": commit})

    def edit_terms(self, d):
        if not self.is_admin():
            return self.send_json(403, {"error": "توکن ادمین لازم است"})
        for t in list(d.get("add", []))[:50]:
            t = str(t).strip()
            if 0 < len(t) <= 60:
                run("INSERT OR IGNORE INTO terms VALUES (?)", (t,))
        for t in list(d.get("remove", []))[:50]:
            run("DELETE FROM terms WHERE term=?", (str(t),))
        reload_terms()
        self.send_json(200, {"terms": sorted(terms, key=str.lower)})

    def fix(self, d):
        if not self.is_admin():
            return self.send_json(403, {"error": "توکن ادمین لازم است"})
        src, new = str(d.get("source", "")).strip(), str(d.get("translation", "")).strip()
        if not src or not new or len(src) > MAX_CHARS or len(new) > MAX_CHARS:
            return self.send_json(400, {"error": "ورودی نامعتبر"})
        mode = d.get("mode", "auto")
        sl, tl = detect(src) if mode == "auto" else (("en", "fa") if mode == "en-fa" else ("fa", "en"))
        if len(src.split()) == 1:
            old = get_entry(src, sl, tl) or {"alt": []}
            put_entry(src, sl, tl, {"t": new, "alt": old["alt"]}, force=True)
        else:
            put_sentence(skey(src, sl, tl), new, force=True)
        self.send_json(200, {"ok": True})

def main():
    if not ADMIN_TOKEN:
        print("هشدار: ADMIN_TOKEN تنظیم نشده؛ ویرایش عبارات و اصلاح ترجمه غیرفعال است.")
    srv = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"listening on {HOST}:{PORT}  engines={ENGINES}")
    srv.serve_forever()

if __name__ == "__main__":
    main()
