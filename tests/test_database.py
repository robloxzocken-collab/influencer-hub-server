import pytest

from influencer_hub_server.database import Database


def test_sources_and_activity_are_persisted(tmp_path):
    database = Database(tmp_path / "test.db")
    source = database.add_source("Creator", "x", "https://x.com/creator/status/1")
    assert source["name"] == "Creator"
    with pytest.raises(ValueError):
        database.add_source("Duplicate", "x", source["url"])
    database.update_source_status(source["id"], "completed")
    database.log_activity("info", "Scan finished")
    assert database.list_sources()[0]["last_status"] == "completed"
    assert database.list_activity()[0]["message"] == "Scan finished"
