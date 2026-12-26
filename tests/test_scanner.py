from influencer_hub_server.config import SettingsStore
from influencer_hub_server.database import Database
from influencer_hub_server.scanner import Scanner


def test_identical_files_keep_only_one_copy(tmp_path):
    database = Database(tmp_path / "test.db")
    settings_store = SettingsStore(tmp_path)
    scanner = Scanner(tmp_path, database, settings_store)
    source = database.add_source("Creator", "tiktok", "https://www.tiktok.com/@creator/video/1")
    media_dir = tmp_path / "media" / "tiktok"
    media_dir.mkdir(parents=True)
    first = media_dir / "first.mp4"
    second = media_dir / "second.mp4"
    first.write_bytes(b"identical video bytes")
    second.write_bytes(b"identical video bytes")

    first_result = scanner.register_file(
        source,
        {"id": "first", "webpage_url": "https://www.tiktok.com/@creator/video/1"},
        first,
    )
    second_result = scanner.register_file(
        source,
        {"id": "second", "webpage_url": "https://www.tiktok.com/@creator/video/2"},
        second,
    )

    assert first_result == "downloaded"
    assert second_result == "duplicate"
    assert first.exists()
    assert not second.exists()
    assert len(database.list_media()) == 1
