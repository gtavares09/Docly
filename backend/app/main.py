import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from .config import AUTO_MIGRATE, CORS_ORIGINS, ENABLE_API_DOCS, ENV, SEED_DEMO, UPLOAD_DIR
from .database import SessionLocal, engine
from .middleware import RequestContextMiddleware, configure_logging
from .routers import auth, content, projects, public, sync, tryit
from .services.seed import seed_demo

logger = logging.getLogger("docly")


def run_migrations() -> None:
    from pathlib import Path

    from alembic import command
    from alembic.config import Config

    root = Path(__file__).resolve().parent.parent
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "migrations"))
    cfg.attributes["skip_logging"] = True
    command.upgrade(cfg, "head")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    configure_logging()
    if AUTO_MIGRATE:
        run_migrations()
    if SEED_DEMO:
        with SessionLocal() as db:
            seed_demo(db)
    logger.info("Docly iniciado (ambiente: %s)", ENV)
    yield


app = FastAPI(
    title="Docly API",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/api/docs" if ENABLE_API_DOCS else None,
    redoc_url=None,
    openapi_url="/api/openapi.json" if ENABLE_API_DOCS else None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(RequestContextMiddleware)


@app.exception_handler(Exception)
async def unhandled(_request, exc: Exception):
    logger.exception("erro interno: %s", exc)
    return JSONResponse({"detail": "Erro interno. Tente novamente em instantes."}, status_code=500)


app.include_router(auth.router)
app.include_router(projects.router)
app.include_router(content.router)
app.include_router(public.router)
app.include_router(tryit.router)
app.include_router(sync.router)
app.mount("/uploads", StaticFiles(directory=UPLOAD_DIR), name="uploads")


@app.get("/api/health", include_in_schema=False)
def health():
    return {"status": "ok"}


@app.get("/api/ready", include_in_schema=False)
def ready():
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001
        return JSONResponse({"status": "unavailable"}, status_code=503)
    return {"status": "ready"}
