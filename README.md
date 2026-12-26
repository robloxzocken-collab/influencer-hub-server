# Influencer Hub Server

A private FastAPI dashboard and API for the Influencer Hub Android app. It stores TikTok, Instagram, and X source links, downloads available public videos and stories, removes duplicate files, and scans sources on a schedule.

## Features

- Browser dashboard for sources, downloaded media, activity, and settings
- Android-compatible JSON API with optional Bearer-token authentication
- SQLite storage for sources, media records, and activity
- JSON settings that can be edited in the dashboard, through the API, or directly in the file
- Automatic scan when a source is added and a recurring daily scan
- Deduplication by platform media ID and SHA-256 file hash
- Optional outbound HTTP, HTTPS, SOCKS5, or SOCKS5H proxy
- Localhost-only home-server default and a separate Modal deployment

## Platform and content limitations

Downloads use `yt-dlp` and the public URLs supplied as sources. Profile pages, playlists, and current stories are not equally supported by every platform or extractor. Individual public post and story URLs are the most reliable inputs. A profile link may not enumerate every post, and expired stories cannot be recovered.

Do not use this server to bypass logins, access controls, DRM, or platform restrictions. Only download content you own or have permission to archive, and follow the applicable platform terms and copyright law.

## Run on the home server

```bash
cd influencer-hub-server
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
export INFLUENCE_HUB_API_TOKEN="replace-with-a-long-random-token"
uvicorn influencer_hub_server.asgi:create_app --factory --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000` on the server. The localhost bind is intentional; do not port-forward this service to the public internet.

Runtime data is stored under `data/` by default:

- `data/settings.json` — editable application settings
- `data/influencer_hub.db` — SQLite database
- `data/media/<platform>/` — downloaded files

Set `INFLUENCE_HUB_DATA_DIR` to use a different persistent directory. Set `INFLUENCE_HUB_SCHEDULER_ENABLED=false` to disable the built-in scheduler when an external scheduler, such as Modal, performs scans.

## Private access from the Android app

Tailscale Serve can expose the localhost service only to devices in your Tailscale tailnet:

```bash
tailscale up
tailscale serve --bg --http=8000
```

The app should use the resulting `https://<machine-name>.<tailnet-name>.ts.net` base URL and send:

```text
Authorization: Bearer <INFLUENCE_HUB_API_TOKEN>
```

Do not enable Tailscale Funnel or another public exposure method for the home server. Twingate is not required when Tailscale Serve is used.

## Settings

The dashboard and Android app share the same settings API. Direct edits to `data/settings.json` are loaded by subsequent API requests and scans; the scheduler checks for interval changes within about a minute.

| Key | Default | Purpose |
| --- | --- | --- |
| `downloads_enabled` | `true` | Enables or pauses downloads |
| `scan_interval_hours` | `24` | Recurring scan interval |
| `proxy_url` | `""` | Optional outbound proxy; empty means direct |
| `request_timeout_seconds` | `30` | Downloader socket timeout |
| `delay_between_requests_seconds` | `2` | Delay between source scans |
| `max_file_size_mb` | `500` | Per-file download limit |

A configured proxy URL is masked by the API. Send `"proxy_url": "********"` to leave it unchanged, a new URL to replace it, or an empty string to clear it. Treat the real value as a secret because it may contain credentials.

## API

All endpoints except `GET /api/health` require the Bearer token when `INFLUENCE_HUB_API_TOKEN` is set.

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/health` | Health check |
| `GET` | `/api/sources` | List sources and scan status |
| `POST` | `/api/sources` | Add a source and queue a scan |
| `GET` | `/api/media` | List unique downloaded media |
| `GET` | `/api/activity` | List recent activity |
| `POST` | `/api/scan` | Queue a scan of all active sources |
| `GET` | `/api/settings` | Read settings |
| `PATCH` | `/api/settings` | Update settings |

Example source creation:

```bash
curl -X POST http://127.0.0.1:8000/api/sources \
  -H "Authorization: Bearer $INFLUENCE_HUB_API_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"name":"Creator","platform":"tiktok","url":"https://www.tiktok.com/@creator/video/1234567890"}'
```

The platform must be `tiktok`, `instagram`, or `x`, and the URL host must match that platform. `twitter.com` URLs are accepted for X.

## Deduplication and scanning

Before downloading, the scanner skips a platform media ID whose file is already recorded. After downloading, it calculates the file's SHA-256 hash. If another record has the same hash, the new file is deleted and the existing file is kept. This handles reposts and identical media with different platform IDs.

The built-in scheduler scans every 24 hours by default. Adding a source or calling `POST /api/scan` queues an immediate scan. Concurrent scans are prevented.

## Modal deployment

Modal is an alternative deployment, not part of the private home-network path. Its ASGI endpoint is publicly reachable by default, so a strong `INFLUENCE_HUB_API_TOKEN` is required.

```bash
pip install -e '.[modal]'
modal setup
modal secret create influencer-hub INFLUENCE_HUB_API_TOKEN='replace-with-a-long-random-token'
modal deploy modal_app.py
```

`modal_app.py` creates or uses the `influencer-hub-data` volume for `/data`, serves the same FastAPI app, and runs a scan every 24 hours. The built-in scheduler is disabled inside Modal to avoid duplicate scheduled scans.

## Tests

```bash
pip install -e '.[dev]'
pytest -q
```

The tests cover configuration, URL validation, settings persistence and masking, API authentication, source creation, SQLite records, and SHA-256 duplicate removal. They do not download platform content or deploy to Modal.
