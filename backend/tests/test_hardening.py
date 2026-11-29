"""CORS allow-list, key-value store, and metadata-store resilience."""
import importlib, os, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class CorsTests(unittest.TestCase):
    def _client(self, **env):
        from fastapi.testclient import TestClient
        old = {k: os.environ.get(k) for k in ("ALLOWED_ORIGINS", "FRONTEND_URL", "ALLOWED_ORIGIN_REGEX")}
        for k in old: os.environ.pop(k, None)
        os.environ.update(env)
        try:
            import app.main as m
            m = importlib.reload(m)
            return TestClient(m.app)
        finally:
            for k, v in old.items():
                if v is None: os.environ.pop(k, None)
                else: os.environ[k] = v

    def _origin(self, c, origin):
        r = c.options("/health", headers={"Origin": origin, "Access-Control-Request-Method": "GET"})
        return r.headers.get("access-control-allow-origin")

    def test_only_listed_origins_allowed(self):
        c = self._client(ALLOWED_ORIGINS="https://a.example.com", FRONTEND_URL="https://b.example.com/")
        self.assertEqual(self._origin(c, "https://a.example.com"), "https://a.example.com")
        self.assertEqual(self._origin(c, "https://b.example.com"), "https://b.example.com")
        self.assertIsNone(self._origin(c, "https://evil.example.com"))

    def test_optional_regex(self):
        c = self._client(ALLOWED_ORIGIN_REGEX=r"^https://lex[a-z0-9-]*\.vercel\.app$")
        self.assertEqual(self._origin(c, "https://lex-git-x.vercel.app"), "https://lex-git-x.vercel.app")
        self.assertIsNone(self._origin(c, "https://other.vercel.app"))


class StoreTests(unittest.TestCase):
    def test_kv_roundtrip_and_error_recovery(self):
        from app.rag.config import get_settings
        from app.rag.metadata_store import MetadataStore
        with tempfile.TemporaryDirectory() as d:
            os.environ["LEXANALYZE_DATA_DIR"] = d
            try:
                s = MetadataStore(get_settings())
                self.assertIsNone(s.kv_get("k"))
                s.kv_set("k", "1"); s.kv_set("k", "2")
                self.assertEqual(s.kv_get("k"), "2")
                with self.assertRaises(Exception): s._exec("SELECT * FROM missing_table")
                self.assertEqual(s.kv_get("k"), "2")        # still usable after a failed query
            finally:
                os.environ.pop("LEXANALYZE_DATA_DIR", None)


if __name__ == "__main__":
    unittest.main()
