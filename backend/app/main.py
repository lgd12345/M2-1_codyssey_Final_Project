import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.auth.routes import install_auth
from app.config import check_configuration, startup_notes
from app.llm_budget import router as llm_budget_router
from app.mail.routes import router as service_mail_router
from app.service_requests.chat import router as service_chat_router
from app.service_requests.pages import router as service_pages_router
from app.service_requests.photos import router as service_photos_router
from app.service_requests.proposals import router as service_proposals_router
from app.service_requests.routes import router as service_requests_router
from app.service_requests.workflow_routes import router as service_workflow_router

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Database schema changes are explicit migrations; app startup is read-only (it never connects).
    shown = logging.getLogger("uvicorn.error")  # the logger uvicorn prints at INFO; the app logger would hide info notes
    check_configuration()  # refuse a leftover RAG_DATABASE_URL that would switch databases
    for level, message in startup_notes():
        shown.log(logging.WARNING if level == 'warning' else logging.INFO, message)
    yield


app = FastAPI(title="Service Desk Agent API", lifespan=lifespan)
install_auth(app)
app.include_router(llm_budget_router)
app.include_router(service_mail_router)
app.include_router(service_requests_router)
app.include_router(service_workflow_router)
app.include_router(service_pages_router)
app.include_router(service_photos_router)
app.include_router(service_chat_router)
app.include_router(service_proposals_router)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


static_dir = Path(os.getenv("STATIC_DIR", Path(__file__).resolve().parent.parent / "static"))
if static_dir.is_dir():
    @app.get("/master", include_in_schema=False)
    @app.get("/master/", include_in_schema=False)
    def master():
        return FileResponse(static_dir / "index.html", headers={"Cache-Control": "no-store"})

    app.mount("/", StaticFiles(directory=static_dir, html=True), name="frontend")
else:
    logger.info("Static directory %s does not exist; frontend mount skipped", static_dir)
