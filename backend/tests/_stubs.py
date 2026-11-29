"""
Minimal stand-ins for pydantic / fastapi / app.auth, installed ONLY when the real packages are missing
(e.g. in a bare sandbox). With the real packages installed these stubs do nothing.
They let the pipeline and route handlers run in unit tests; they do not test FastAPI's own wiring.
"""
import copy, importlib, sys, types

def _missing(name):
    try: importlib.import_module(name); return False
    except Exception: return True

def install():
    if _missing("pydantic"):
        m = types.ModuleType("pydantic")
        class _F:
            def __init__(self, default=Ellipsis, **kw): self.default = default
        def Field(default=Ellipsis, **kw): return _F(default)
        class BaseModel:
            def __init__(self, **kw):
                fields = {}
                for klass in reversed(type(self).__mro__):
                    for n in getattr(klass, "__annotations__", {}): fields[n] = klass
                for n, klass in fields.items():
                    if n in kw: v = kw[n]
                    else:
                        d = getattr(klass, n, Ellipsis)
                        d = d.default if isinstance(d, _F) else d
                        if d is Ellipsis: raise TypeError(f"missing required field {n}")
                        v = copy.deepcopy(d)
                    setattr(self, n, v)
            def model_dump(self):
                def dump(v):
                    if isinstance(v, BaseModel): return v.model_dump()
                    if isinstance(v, list): return [dump(x) for x in v]
                    return v
                return {n: dump(getattr(self, n)) for klass in reversed(type(self).__mro__) for n in getattr(klass, "__annotations__", {})}
        m.BaseModel, m.Field = BaseModel, Field; sys.modules["pydantic"] = m
    if _missing("fastapi"):
        fa = types.ModuleType("fastapi"); sec = types.ModuleType("fastapi.security")
        class HTTPException(Exception):
            def __init__(self, status_code, detail=None, headers=None): self.status_code, self.detail = status_code, detail
        class APIRouter:
            def __init__(self, prefix="", tags=None): self.prefix, self.routes = prefix, []
            def _reg(self, method):
                def deco(path, **kw):
                    def inner(fn): self.routes.append((method, self.prefix + path, fn)); return fn
                    return inner
                return deco
            def __getattr__(self, n):
                if n in ("get", "post", "delete", "put"): return self._reg(n.upper())
                raise AttributeError(n)
        fa.HTTPException, fa.APIRouter = HTTPException, APIRouter
        fa.Depends = lambda fn=None: ("__depends__", fn); fa.status = types.SimpleNamespace(HTTP_401_UNAUTHORIZED=401)
        sec.HTTPBearer = lambda auto_error=True: object(); sec.HTTPAuthorizationCredentials = type("C", (), {})
        sys.modules["fastapi"], sys.modules["fastapi.security"] = fa, sec
    if _missing("jose") or _missing("passlib"):
        a = types.ModuleType("app.auth")
        a.verify_access_token = lambda t: None if t in ("", "bad") else f"user-{t}"
        sys.modules["app.auth"] = a
install()
