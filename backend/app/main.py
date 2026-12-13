from contextlib import asynccontextmanager
import os
from pathlib import Path

from anyio import create_task_group
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.database import engine

from app.api.routes.accounts import router as accounts_router
from app.api.routes.insights import router as insights_router
from app.api.routes.research import router as research_router
from app.api.routes.workflow import router as workflow_router
from app.services.workflow_runner import recover_workflows


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with create_task_group() as tasks:
        tasks.start_soon(recover_workflows)
        yield
        tasks.cancel_scope.cancel()


app = FastAPI(
    lifespan=lifespan,
    title="AI Research Automation System",
    description="An AI-powered academic research automation platform",
    version="0.1.0",
)


app.include_router(accounts_router)
app.include_router(research_router)
app.include_router(insights_router)
app.include_router(workflow_router)


@app.get("/healthz")
def health():
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        raise HTTPException(503, "Database unavailable") from exc
    return {"status": "ok"}


frontend_dist = os.getenv("PAPERX_FRONTEND_DIST")
if frontend_dist:
    app.mount("/", StaticFiles(directory=Path(frontend_dist), html=True), name="frontend")
else:
    @app.get("/")
    def root():
        return {"message": "AI Research Automation System API is running"}
