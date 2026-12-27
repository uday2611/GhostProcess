from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.web import mount_frontend


def test_single_origin_routes(tmp_path):
    (tmp_path / "index.html").write_text("<main>GhostProcess</main>")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text("const demo = true;")
    app = create_app(Settings(_env_file=None, public_demo=True,
                              database_url=f"sqlite:///{tmp_path.as_posix()}/base.sqlite"))
    mount_frontend(app, tmp_path)
    with TestClient(app) as client:
        for path in ["/", "/welcome", "/investigations/abc/replay", "/chaos-lab"]:
            assert client.get(path).text == "<main>GhostProcess</main>"
        assert client.head("/").status_code == 200
        assert client.get("/assets/app.js").text == "const demo = true;"
        assert client.get("/assets/missing.js").status_code == 404
        assert client.get("/api/v1/unknown").status_code == 404
        assert client.get("/api/v1/ready").json() == {"status": "ready"}
        assert client.get("/api/v1/environments").status_code == 401
