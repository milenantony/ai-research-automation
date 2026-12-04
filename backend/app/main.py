from contextlib import asynccontextmanager

from anyio import create_task_group
from fastapi import FastAPI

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


@app.get("/")
def root():
    return {
        "message": "AI Research Automation System API is running"
    }