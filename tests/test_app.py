"""تست‌های بک‌اند — اجرا:  python3 -m unittest discover -s tests -v
(بدون اینترنت و بدون وابستگی؛ موتور ترجمه با نمونه‌ی جعلی جایگزین می‌شود)"""
import http.client, json, os, sys, tempfile, threading, unittest
from http.server import ThreadingHTTPServer

os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="translator-test-")
os.environ["ADMIN_TOKEN"] = "secret-token"
os.environ["ENGINES"] = "google"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app  # noqa: E402


def fake_engine(text, sl, tl):
    return "ترجمه:" + text if tl == "fa" else "tr:" + text


class Base(unittest.TestCase):
    def setUp(self):
        self._orig = dict(app.ENGINE_FUNCS)
        app.ENGINE_FUNCS["google"] = (fake_engine, 2400)
        app.down.clear(); app.session.clear(); app.hits.clear()
        with app.dblock:
            app.db.execute("DELETE FROM words"); app.db.execute("DELETE FROM sentences"); app.db.commit()
        app.row_counts.update(words=0, sentences=0)

    def tearDown(self):
        app.ENGINE_FUNCS.clear(); app.ENGINE_FUNCS.update(self._orig)


class PureFunctions(Base):
    def test_detect(self):
        self.assertEqual(app.detect("hello world"), ("en", "fa"))
        self.assertEqual(app.detect("سلام دنیا"), ("fa", "en"))

    def test_protect_restore_roundtrip(self):
        text = "run `rm -rf x` on docker see https://a.b/c?d=1"
        prot, saved = app.protect(text)
        self.assertNotIn("docker", prot)
        self.assertNotIn("https://", prot)
        self.assertEqual(app.restore(prot, saved), text)

    def test_restore_tolerates_spaces_added_by_engine(self):
        _, saved = app.protect("use docker now")
        self.assertEqual(app.restore("از QQ 0 QQ استفاده کن", saved), "از docker استفاده کن")

    def test_chunk_text_respects_byte_limit(self):
        text = " ".join(["word"] * 500) + ". " + " ".join(["دیگر"] * 300) + "."
        for limit in (450, 2400):
            parts = app.chunk_text(text, limit)
            self.assertTrue(all(len(p.encode()) <= limit for p in parts), limit)
            self.assertEqual(" ".join(parts).split(), text.split())

    def test_hard_split_long_sentence_without_punctuation(self):
        parts = app.chunk_text("a " * 1000, 100)
        self.assertTrue(all(len(p.encode()) <= 100 for p in parts))

    def test_client_ip_only_trusts_header_from_loopback(self):
        spoof = {"X-Real-IP": "1.2.3.4"}
        self.assertEqual(app.client_ip("127.0.0.1", spoof), "1.2.3.4")   # از Nginx
        self.assertEqual(app.client_ip("127.0.0.1", {}), "127.0.0.1")
        self.assertEqual(app.client_ip("203.0.113.9", spoof), "203.0.113.9")  # جعل مستقیم

    def test_rate_limit(self):
        self.assertTrue(all(app.allow("ip", "c", 3) for _ in range(3)))
        self.assertFalse(app.allow("ip", "c", 3))
        self.assertTrue(app.allow("other", "c", 3))


class Translation(Base):
    def test_line_keeps_protected_terms(self):
        out, stats, _ = app.translate_text("please install docker", "en", "fa", commit=True)
        self.assertIn("docker", out)
        self.assertEqual(stats["new"], 1)

    def test_second_call_hits_cache(self):
        app.translate_text("good morning", "en", "fa", commit=True)
        _, stats, _ = app.translate_text("good morning", "en", "fa", commit=True)
        self.assertEqual(stats["cached"], 1)
        self.assertEqual(stats["new"], 0)

    def test_preview_is_not_persisted(self):
        app.translate_text("some preview text", "en", "fa", commit=False)
        self.assertEqual(app.row_counts["sentences"], 0)

    def test_fallback_engine_result_not_persisted(self):
        app.ENGINES[:] = ["google", "mymemory"]
        def boom(*a): raise RuntimeError("blocked")
        app.ENGINE_FUNCS["google"] = (boom, 2400)
        app.ENGINE_FUNCS["mymemory"] = (fake_engine, 450)
        try:
            out, stats, _ = app.translate_text("weak fallback text", "en", "fa", commit=True)
        finally:
            app.ENGINES[:] = ["google"]
        self.assertTrue(out.startswith("ترجمه:"))
        self.assertEqual(app.row_counts["sentences"], 0)

    def test_offline_falls_back_to_wordwise(self):
        app.put_entry("hello", "en", "fa", {"t": "سلام", "alt": []})
        def boom(*a): raise RuntimeError("offline")
        app.ENGINE_FUNCS["google"] = (boom, 2400)
        out, stats, _ = app.translate_text("hello, friend", "en", "fa", commit=True)
        self.assertEqual(stats["offline"], 1)
        self.assertTrue(out.startswith("سلام،"))


class RowCap(Base):
    def test_cap_stops_new_rows_but_not_updates_or_force(self):
        old = app.MAX_ROWS
        app.MAX_ROWS = 2
        try:
            self.assertTrue(app.put_sentence("k1", "a"))
            self.assertTrue(app.put_sentence("k2", "b"))
            self.assertFalse(app.put_sentence("k3", "c"))          # سقف پر شد
            self.assertTrue(app.put_sentence("k1", "a2"))           # به‌روزرسانی مجاز است
            self.assertEqual(app.get_sentence("k1"), "a2")
            self.assertTrue(app.put_sentence("k3", "c", force=True))  # ادمین مستثنی است
            self.assertEqual(app.row_counts["sentences"], 3)
        finally:
            app.MAX_ROWS = old


class HttpApi(Base):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def call(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Content-Type": "application/json", **(headers or {})}
        c.request(method, path, json.dumps(body) if body is not None else None, h)
        r = c.getresponse()
        return r.status, json.loads(r.read() or b"{}")

    def test_health_and_stats(self):
        self.assertEqual(self.call("GET", "/api/health"), (200, {"ok": True}))
        self.assertIn("words", self.call("GET", "/api/stats")[1])

    def test_translate_commit_default_persists_and_false_does_not(self):
        st, j = self.call("POST", "/api/translate", {"text": "see you tomorrow"})
        self.assertEqual(st, 200); self.assertTrue(j["committed"])
        st, j = self.call("POST", "/api/translate", {"text": "another preview line", "commit": False})
        self.assertFalse(j["committed"])
        self.assertEqual(app.row_counts["sentences"], 1)

    def test_too_long_rejected(self):
        st, _ = self.call("POST", "/api/translate", {"text": "a" * (app.MAX_CHARS + 1)})
        self.assertEqual(st, 413)

    def test_admin_endpoints_require_token(self):
        self.assertEqual(self.call("POST", "/api/terms", {"add": ["foo"]})[0], 403)
        self.assertEqual(self.call("POST", "/api/fix", {"source": "a b", "translation": "x"})[0], 403)
        ok = {"X-Admin-Token": "secret-token"}
        self.assertEqual(self.call("POST", "/api/auth", {}, ok)[0], 200)
        self.assertEqual(self.call("POST", "/api/fix", {"source": "good night", "translation": "شب بخیر", "mode": "en-fa"}, ok)[0], 200)
        self.assertEqual(app.get_sentence(app.skey("good night", "en", "fa")), "شب بخیر")

    def test_spoofed_real_ip_from_loopback_is_limited_per_header_value(self):
        # Nginx همیشه X-Real-IP را خودش می‌گذارد؛ هر مقدار جدا شمرده می‌شود و محدودیت اعمال می‌شود
        codes = [self.call("POST", "/api/translate", {"text": f"line number {i}"}, {"X-Real-IP": "9.9.9.9"})[0] for i in range(35)]
        self.assertEqual(codes[:30], [200] * 30)
        self.assertEqual(codes[30:], [429] * 5)

    def test_bad_json_and_unknown_route(self):
        c = http.client.HTTPConnection("127.0.0.1", self.port); c.request("POST", "/api/translate", b"{bad", {"Content-Length": "4"})
        self.assertEqual(c.getresponse().status, 400)
        self.assertEqual(self.call("GET", "/nope")[0], 404)


if __name__ == "__main__":
    unittest.main()
