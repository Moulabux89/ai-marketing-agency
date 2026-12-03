from fastapi import FastAPI
from sqlalchemy import text

from .api import auth, businesses, organizations, tasks
from .config import get_settings
from .deps import DB

get_settings()  # fail at startup if configuration is missing or weak

app = FastAPI(title="AI Ecommerce Marketing Agency API", version="0.1.0")
for module in (auth, organizations, businesses, tasks):
    app.include_router(module.router, prefix="/api/v1")


@app.get("/health", tags=["system"])
def health(db: DB):
    db.execute(text("SELECT 1"))
    return {"status": "ok"}
