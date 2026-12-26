from __future__ import annotations

import hashlib
import os
import threading
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .config import Settings, SettingsStore
from .database import Database


class Scanner:
    def __init__(self, data_dir: Path, database: Database, settings_store: SettingsStore):
        self.data_dir = data_dir
        self.database = database
        self.settings_store = settings_store
        self._lock = threading.Lock()

    @staticmethod
    def sha256_file(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

    def sanitize_error(self, error: Exception, settings: Settings) -> str:
        message = str(error)
        secrets = [settings.proxy_url, os.environ.get("INFLUENCE_HUB_API_TOKEN", "")]
        if settings.proxy_url:
            secrets.append(urlparse(settings.proxy_url).netloc)
        for secret in secrets:
            if secret:
                message = message.replace(secret, "[redacted]")
        return message[:1000]

    def register_file(self, source: dict[str, Any], entry: dict[str, Any], path: Path) -> str:
        digest = self.sha256_file(path)
        duplicate = self.database.find_media_by_hash(digest)
        if duplicate:
            path.unlink(missing_ok=True)
            self.database.log_activity(
                "info",
                f"Removed duplicate file for media ID {entry.get('id')}; kept {duplicate['file_path']}",
            )
            return "duplicate"
        source_url = entry.get("webpage_url") or source["url"]
        media_type = "story" if entry.get("is_story") or "/story" in source_url else "video"
        self.database.add_media(
            source_id=source["id"],
            platform=source["platform"],
            external_id=str(entry["id"]),
            source_url=source_url,
            media_type=media_type,
            file_path=str(path.relative_to(self.data_dir)),
            sha256=digest,
        )
        return "downloaded"

    def scan_source(self, source: dict[str, Any], settings: Settings) -> dict[str, int]:
        import yt_dlp

        self.database.update_source_status(source["id"], "scanning")
        media_dir = self.data_dir / "media" / source["platform"]
        media_dir.mkdir(parents=True, exist_ok=True)
        maximum_bytes = settings.max_file_size_mb * 1024 * 1024
        options: dict[str, Any] = {
            "outtmpl": str(media_dir / "%(id)s.%(ext)s"),
            "socket_timeout": settings.request_timeout_seconds,
            "retries": 3,
            "continuedl": True,
            "noplaylist": False,
            "max_filesize": maximum_bytes,
            "quiet": True,
            "no_warnings": True,
        }
        if settings.proxy_url:
            options["proxy"] = settings.proxy_url
        counts = {"downloaded": 0, "skipped": 0, "duplicate": 0, "errors": 0}
        with yt_dlp.YoutubeDL(options) as ydl:
            info = ydl.extract_info(source["url"], download=False)
            if not info:
                raise RuntimeError("No media information was returned")
            entries = info.get("entries") if info.get("_type") in {"playlist", "multi_video"} else None
            if entries is None:
                entries = [info]
            for entry in entries:
                if not entry:
                    continue
                try:
                    if entry.get("_type") == "url" or not entry.get("formats"):
                        target = entry.get("webpage_url") or entry.get("url")
                        if not target:
                            continue
                        entry = ydl.extract_info(target, download=False)
                    external_id = str(entry.get("id") or "").strip()
                    if not external_id:
                        counts["errors"] += 1
                        self.database.log_activity("error", f"Skipped media without an ID from {source['name']}")
                        continue
                    existing = self.database.find_media_by_external_id(source["platform"], external_id)
                    if existing:
                        existing_path = self.data_dir / existing["file_path"]
                        if existing_path.exists():
                            counts["skipped"] += 1
                            continue
                        self.database.delete_media(existing["id"])
                    file_size = entry.get("filesize") or entry.get("filesize_approx")
                    if file_size and file_size > maximum_bytes:
                        counts["skipped"] += 1
                        self.database.log_activity(
                            "info", f"Skipped media ID {external_id} because it exceeds the size limit"
                        )
                        continue
                    result = ydl.process_ie_result(entry, download=True)
                    downloads = result.get("requested_downloads") or []
                    if downloads and downloads[0].get("filepath"):
                        path = Path(downloads[0]["filepath"])
                    else:
                        path = Path(ydl.prepare_filename(entry))
                    if not path.exists():
                        matches = sorted(media_dir.glob(f"{external_id}.*"))
                        if len(matches) == 1:
                            path = matches[0]
                    if not path.exists():
                        raise FileNotFoundError(f"Downloaded file for media ID {external_id} was not found")
                    outcome = self.register_file(source, entry, path)
                    counts[outcome] += 1
                except Exception as exc:
                    counts["errors"] += 1
                    message = self.sanitize_error(exc, settings)
                    self.database.log_activity("error", f"{source['name']}: {message}")
        status = "completed_with_errors" if counts["errors"] else "completed"
        self.database.update_source_status(source["id"], status)
        return counts

    def run(self) -> dict[str, Any]:
        if not self._lock.acquire(blocking=False):
            return {"status": "already_running"}
        try:
            settings = self.settings_store.load()
            if not settings.downloads_enabled:
                self.database.log_activity("info", "Scan skipped because downloads are disabled")
                return {"status": "disabled"}
            sources = self.database.list_active_sources()
            totals = {"sources": len(sources), "downloaded": 0, "skipped": 0, "duplicate": 0, "errors": 0}
            for index, source in enumerate(sources):
                try:
                    counts = self.scan_source(source, settings)
                    for key in ("downloaded", "skipped", "duplicate", "errors"):
                        totals[key] += counts[key]
                except Exception as exc:
                    message = self.sanitize_error(exc, settings)
                    totals["errors"] += 1
                    self.database.log_activity("error", f"{source['name']}: {message}")
                    self.database.update_source_status(source["id"], "error", message)
                if index < len(sources) - 1 and settings.delay_between_requests_seconds:
                    time.sleep(settings.delay_between_requests_seconds)
            totals["status"] = "completed"
            self.database.log_activity("info", f"Scan finished: {totals}")
            return totals
        finally:
            self._lock.release()
