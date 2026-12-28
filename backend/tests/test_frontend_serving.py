"""前端入口统一回归：8801 同源托管 React dist，旧单页退役不回退。"""
import sys
from pathlib import Path

sys.path.insert(0, "backend")

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.platform.frontend_serving import register_frontend, resolve_frontend_dist

ROOT = Path(__file__).resolve().parents[2]


def _make_dist(root: Path) -> Path:
    dist = root / "frontend-app" / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text(
        '<!doctype html><title>StaffOS React</title><div id="root"></div>',
        encoding="utf-8")
    (dist / "assets" / "index-abc.js").write_text("console.log(1)", encoding="utf-8")
    (dist / "manifest.webmanifest").write_text('{"name":"StaffOS"}', encoding="utf-8")
    (dist / "sw.js").write_text("// sw", encoding="utf-8")
    return dist


def _client(root: Path) -> TestClient:
    app = FastAPI()

    @app.get("/api/health")
    def health():
        return {"ok": True}

    register_frontend(app, root, environ={})
    return TestClient(app)


def test_serves_react_dist_spa_and_root_files(tmp_path):
    _make_dist(tmp_path)
    c = _client(tmp_path)
    r = c.get("/")
    assert r.status_code == 200 and "StaffOS React" in r.text
    assert r.headers.get("cache-control") == "no-cache"
    # SPA 深链回退同一 index
    r = c.get("/employees/123")
    assert r.status_code == 200 and "StaffOS React" in r.text
    # 构建资源与 PWA 根文件直达
    assert c.get("/assets/index-abc.js").status_code == 200
    assert c.get("/manifest.webmanifest").json() == {"name": "StaffOS"}
    assert c.get("/sw.js").status_code == 200
    # 真实 API 不受影响
    assert c.get("/api/health").json() == {"ok": True}


def test_api_unknown_not_swallowed_and_traversal_blocked(tmp_path):
    _make_dist(tmp_path)
    (tmp_path / "secret.txt").write_text("SECRET", encoding="utf-8")
    c = _client(tmp_path)
    for path in ("/api/nope", "/v2/nope"):
        r = c.get(path)
        assert r.status_code == 404 and r.json() == {"detail": "不存在"}
    r = c.get("/../secret.txt")
    assert "SECRET" not in r.text
    r = c.get("/%2e%2e/secret.txt")
    assert "SECRET" not in r.text


def test_missing_dist_honest_503_no_legacy_fallback(tmp_path):
    # 即使旧单页存在，也不回退托管它
    legacy = tmp_path / "frontend"
    legacy.mkdir()
    (legacy / "index.html").write_text("OLD LEGACY PAGE", encoding="utf-8")
    c = _client(tmp_path)
    r = c.get("/")
    assert r.status_code == 503
    assert "npm run build" in r.text and "已退役" in r.text
    assert "OLD LEGACY PAGE" not in r.text
    assert c.get("/api/health").json() == {"ok": True}
    assert c.get("/api/nope").status_code == 404


def test_resolve_dist_env_override(tmp_path):
    assert resolve_frontend_dist(tmp_path, {}) == tmp_path / "frontend-app" / "dist"
    assert resolve_frontend_dist(
        tmp_path, {"STAFFOS_FRONTEND_DIST": "custom/dist"}) == tmp_path / "custom" / "dist"
    assert resolve_frontend_dist(
        tmp_path, {"STAFFOS_FRONTEND_DIST": "/srv/dist"}) == Path("/srv/dist")


def test_dockerfile_multistage_builds_frontend_no_legacy():
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "AS frontend-build" in dockerfile
    assert "npm ci" in dockerfile and "npm run build" in dockerfile
    assert "COPY --from=frontend-build /build/dist frontend-app/dist" in dockerfile
    assert "COPY frontend frontend" not in dockerfile
    # 旧页退役说明在位
    assert "已退役" in (ROOT / "frontend" / "README.md").read_text(encoding="utf-8")


def test_main_app_root_is_react_or_honest_503():
    from app.main import FRONTEND_DIST, app

    c = TestClient(app)
    r = c.get("/")
    if (FRONTEND_DIST / "index.html").is_file():
        assert r.status_code == 200
        assert 'id="root"' in r.text  # React 壳，不是旧单页
    else:
        assert r.status_code == 503 and "npm run build" in r.text
    assert c.get("/api/health").status_code == 200
    assert c.get("/api/definitely-not-a-route").status_code == 404
