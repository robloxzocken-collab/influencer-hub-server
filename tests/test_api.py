import json

import pytest
from fastapi.testclient import TestClient

from influencer_hub_server.asgi import create_app
from influencer_hub_server.config import SettingsStore


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("INFLUENCE_HUB_SCHEDULER_ENABLED", "false")
    monkeypatch.delenv("INFLUENCE_HUB_API_TOKEN", raising=False)
    SettingsStore(tmp_path).update({"downloads_enabled": False})
    with TestClient(create_app(tmp_path)) as test_client:
        yield test_client


def test_dashboard_and_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}
    dashboard = client.get("/")
    assert dashboard.status_code == 200
    assert "Server dashboard" in dashboard.text


def test_settings_can_be_changed_through_api_and_file(client, tmp_path):
    response = client.patch(
        "/api/settings",
        json={"scan_interval_hours": 12, "proxy_url": "http://proxy.local:8080"},
    )
    assert response.status_code == 200
    assert response.json()["proxy_url"] == "********"
    assert response.json()["proxy_configured"] is True
    saved = json.loads((tmp_path / "settings.json").read_text())
    assert saved["scan_interval_hours"] == 12
    assert saved["proxy_url"] == "http://proxy.local:8080"

    unchanged = client.patch("/api/settings", json={"proxy_url": "********"})
    assert unchanged.status_code == 200
    assert json.loads((tmp_path / "settings.json").read_text())["proxy_url"] == "http://proxy.local:8080"


def test_source_creation_validates_and_queues_scan(client):
    invalid = client.post(
        "/api/sources",
        json={"name": "Wrong", "platform": "tiktok", "url": "https://www.instagram.com/reel/1/"},
    )
    assert invalid.status_code == 422

    response = client.post(
        "/api/sources",
        json={"name": "Creator", "platform": "tiktok", "url": "https://www.tiktok.com/@creator/video/1"},
    )
    assert response.status_code == 202
    assert client.get("/api/sources").json()[0]["name"] == "Creator"


def test_api_token_protects_private_endpoints(tmp_path, monkeypatch):
    monkeypatch.setenv("INFLUENCE_HUB_SCHEDULER_ENABLED", "false")
    monkeypatch.setenv("INFLUENCE_HUB_API_TOKEN", "test-secret")
    with TestClient(create_app(tmp_path)) as test_client:
        assert test_client.get("/api/health").status_code == 200
        assert test_client.get("/api/sources").status_code == 401
        authorized = test_client.get("/api/sources", headers={"Authorization": "Bearer test-secret"})
        assert authorized.status_code == 200
