from pathlib import Path

import modal

app = modal.App("influencer-hub-server")
image = (
    modal.Image.debian_slim()
    .pip_install("fastapi>=0.115", "pydantic>=2.7", "yt-dlp>=2024.8.6")
    .add_local_python_source("influencer_hub_server")
)
volume = modal.Volume.from_name("influencer-hub-data", create_if_missing=True)
secret = modal.Secret.from_name("influencer-hub")
function_environment = {
    "INFLUENCE_HUB_DATA_DIR": "/data",
    "INFLUENCE_HUB_SCHEDULER_ENABLED": "false",
}


@app.function(image=image, volumes={"/data": volume}, secrets=[secret], env=function_environment)
@modal.asgi_app()
def serve():
    from influencer_hub_server.asgi import create_app

    return create_app(Path("/data"))


@app.function(
    image=image,
    volumes={"/data": volume},
    secrets=[secret],
    env=function_environment,
    schedule=modal.Period(hours=24),
)
def daily_scan():
    from influencer_hub_server.config import SettingsStore
    from influencer_hub_server.database import Database
    from influencer_hub_server.scanner import Scanner

    data_dir = Path("/data")
    database = Database(data_dir / "influencer_hub.db")
    settings_store = SettingsStore(data_dir)
    result = Scanner(data_dir, database, settings_store).run()
    volume.commit()
    return result
