import json

import pytest

from influencer_hub_server.config import (
    Settings,
    SettingsStore,
    infer_platform,
    validate_proxy_url,
    validate_source_url,
)


def test_infers_supported_platforms():
    assert infer_platform("https://www.tiktok.com/@user/video/1") == "tiktok"
    assert infer_platform("https://www.instagram.com/reel/1/") == "instagram"
    assert infer_platform("https://x.com/user/status/1") == "x"
    assert infer_platform("https://twitter.com/user/status/1") == "x"
    assert infer_platform("https://example.com/video/1") is None


def test_rejects_mismatched_or_credentialed_source_urls():
    with pytest.raises(ValueError):
        validate_source_url("tiktok", "https://www.instagram.com/reel/1/")
    with pytest.raises(ValueError):
        validate_source_url("x", "https://user:password@x.com/user/status/1")


def test_validates_proxy_schemes():
    assert validate_proxy_url("http://proxy.local:8080") == "http://proxy.local:8080"
    assert validate_proxy_url("") == ""
    with pytest.raises(ValueError):
        validate_proxy_url("file:///tmp/proxy")


def test_settings_store_persists_json(tmp_path):
    store = SettingsStore(tmp_path)
    settings = store.update({"scan_interval_hours": 12, "downloads_enabled": False})
    assert settings.scan_interval_hours == 12
    saved = json.loads((tmp_path / "settings.json").read_text())
    assert saved["scan_interval_hours"] == 12
    assert saved["downloads_enabled"] is False
    assert Settings.model_validate(saved) == settings
