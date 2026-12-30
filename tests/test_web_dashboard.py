"""Exercise the loopback dashboard without external services."""
import json
import threading
import urllib.error
import urllib.request

import pytest

from aarohi.config import load_settings
from aarohi.web import server as dashboard


@pytest.fixture
def running_server(tmp_path, monkeypatch):
    monkeypatch.setenv("AAROHI_HOME", str(tmp_path))
    settings = load_settings(project_root=tmp_path, load_env_file=False)
    server = dashboard.create_server(settings, port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()
    thread.join(timeout=5)


def _post(base, path, data, token):
    request = urllib.request.Request(
        base + path, data=json.dumps(data).encode(),
        headers={"Content-Type": "application/json", "X-Aarohi-Token": token}, method="POST",
    )
    with urllib.request.urlopen(request) as response:
        return json.load(response)


def _token(base):
    with urllib.request.urlopen(base) as response:
        page = response.read().decode()
    return page.split('name="aarohi-token" content="', 1)[1].split('"', 1)[0]


def test_dashboard_page_and_token_protection(running_server):
    token = _token(running_server)
    assert len(token) >= 32
    with urllib.request.urlopen(running_server + "/api/state") as response:
        assert json.load(response)["voice"] == "pending"
    with pytest.raises(urllib.error.HTTPError) as error:
        _post(running_server, "/api/editorial", {}, "wrong")
    assert error.value.code == 403
    request = urllib.request.Request(running_server, headers={"Host": "evil.example"})
    with pytest.raises(urllib.error.HTTPError) as error:
        urllib.request.urlopen(request)
    assert error.value.code == 403


def test_demo_editorial_and_silent_preview(running_server, monkeypatch):
    token = _token(running_server)
    result = _post(running_server, "/api/editorial", {"category": "gaming", "live": False}, token)
    assert result["is_mock"] and not result["production_eligible"]
    topic_id = result["selected_topic"]["id"]
    def render(script, narration, portrait, output, *, preview_label):
        assert narration is None and "DEMO" in preview_label
        output.write_bytes(b"test video")
        return 48.0
    monkeypatch.setattr(dashboard, "render_video", render)
    preview = _post(running_server, "/api/preview", {"topic_id": topic_id}, token)
    assert preview["demo"] and preview["voice"] == "pending" and not preview["published"]
    with urllib.request.urlopen(running_server + preview["url"]) as response:
        assert response.read() == b"test video"


def test_invalid_preview_is_rejected(running_server):
    with pytest.raises(urllib.error.HTTPError) as error:
        _post(running_server, "/api/preview", {"topic_id": "missing"}, _token(running_server))
    assert error.value.code == 400
