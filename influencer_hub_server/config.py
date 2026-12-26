from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

PLATFORM_DOMAINS = {
    "tiktok": ("tiktok.com",),
    "instagram": ("instagram.com",),
    "x": ("x.com", "twitter.com"),
}
MASKED_PROXY = "********"


def _matches_domain(hostname: str, domain: str) -> bool:
    return hostname == domain or hostname.endswith(f".{domain}")


def infer_platform(url: str) -> str | None:
    hostname = (urlparse(url).hostname or "").lower()
    for platform, domains in PLATFORM_DOMAINS.items():
        if any(_matches_domain(hostname, domain) for domain in domains):
            return platform
    return None


def validate_source_url(platform: str, url: str) -> str:
    if platform not in PLATFORM_DOMAINS:
        raise ValueError(f"Unsupported platform: {platform}")
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Source URL must be an absolute HTTP or HTTPS URL")
    if parsed.username or parsed.password:
        raise ValueError("Source URL must not contain credentials")
    hostname = parsed.hostname.lower()
    if not any(_matches_domain(hostname, domain) for domain in PLATFORM_DOMAINS[platform]):
        raise ValueError(f"URL does not belong to {platform}")
    return url


def validate_proxy_url(value: str) -> str:
    if not value:
        return ""
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https", "socks5", "socks5h"} or not parsed.hostname:
        raise ValueError("Proxy URL must use HTTP, HTTPS, SOCKS5, or SOCKS5H and include a host")
    return value


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    downloads_enabled: bool = True
    scan_interval_hours: int = Field(default=24, ge=1, le=8760)
    proxy_url: str = ""
    request_timeout_seconds: int = Field(default=30, ge=5, le=300)
    delay_between_requests_seconds: float = Field(default=2, ge=0, le=60)
    max_file_size_mb: int = Field(default=500, ge=1, le=5000)

    @field_validator("proxy_url")
    @classmethod
    def valid_proxy_url(cls, value: str) -> str:
        return validate_proxy_url(value)


def serialize_settings(settings: Settings) -> dict[str, Any]:
    data = settings.model_dump()
    data["proxy_configured"] = bool(settings.proxy_url)
    if settings.proxy_url:
        data["proxy_url"] = MASKED_PROXY
    return data


def get_data_dir() -> Path:
    return Path(os.environ.get("INFLUENCE_HUB_DATA_DIR", str(Path.cwd() / "data"))).expanduser()


class SettingsStore:
    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
        self.path = data_dir / "settings.json"
        self.data_dir.mkdir(parents=True, exist_ok=True)

    def load(self) -> Settings:
        if not self.path.exists():
            settings = Settings()
            self.save(settings)
            return settings
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError("Settings file is not readable valid JSON") from exc
        try:
            return Settings.model_validate(raw)
        except ValidationError as exc:
            raise ValueError("Settings file failed validation") from exc

    def save(self, settings: Settings) -> None:
        temporary = self.path.with_name(f"{self.path.name}.tmp")
        with temporary.open("w", encoding="utf-8") as handle:
            json.dump(settings.model_dump(), handle, indent=2, sort_keys=True)
            handle.write("\n")
        os.chmod(temporary, 0o600)
        os.replace(temporary, self.path)

    def update(self, changes: dict[str, Any]) -> Settings:
        data = self.load().model_dump()
        data.update(changes)
        settings = Settings.model_validate(data)
        self.save(settings)
        return settings
