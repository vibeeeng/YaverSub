from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi import HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from app.api.downloader_routes import router as downloader_router
from app.api.montage_routes import router as montage_router
from app.api.routes import router
from app.config import get_settings
from app.downloader.service import stop_active_downloads
from app.downloader.store import DownloadStore, recover_interrupted_downloads
from app.jobs.recovery import recover_active_jobs_after_restart
from app.jobs.store import JobStore


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    recover_active_jobs_after_restart(JobStore(settings.jobs_dir))
    download_store = DownloadStore(
        settings.download_state_dir,
        settings.downloads_dir,
    )
    recover_interrupted_downloads(download_store)
    try:
        yield
    finally:
        stop_active_downloads(download_store)


app = FastAPI(title="YaverSub API", lifespan=lifespan)
desktop_static_dir = Path(__file__).parent / "static" / "desktop"

app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)


@app.get("/", include_in_schema=False)
def web_ui() -> FileResponse:
    return FileResponse(Path(__file__).parent / "static" / "index.html")


@app.get("/desktop", include_in_schema=False)
def desktop_ui() -> FileResponse:
    index_path = desktop_static_dir / "index.html"
    if not index_path.exists():
        raise HTTPException(status_code=404, detail="Desktop build is not available")
    return FileResponse(index_path)


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> Response:
    return Response(status_code=204)


app.include_router(router)
app.include_router(montage_router)
app.include_router(downloader_router)
app.mount("/desktop", StaticFiles(directory=desktop_static_dir, html=True, check_dir=False), name="desktop")
