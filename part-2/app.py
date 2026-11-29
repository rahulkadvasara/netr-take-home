"""FastAPI Application for Peakfuel 'The Morning Page' Dashboard & Ask-Box."""
import os
import sys
from pathlib import Path
from typing import Any, Dict, Optional

# Ensure part-2 is in sys.path
current_dir = Path(__file__).resolve().parent
if str(current_dir) not in sys.path:
    sys.path.insert(0, str(current_dir))

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from analytics import (
    get_competitor_watch,
    get_daily_visibility,
    get_lost_ground_breakdown,
    get_morning_brief,
    get_stockout_alerts,
)
from ask_box import ask
from checks import run_quality_checks
from db import DB_PATH, init_db

app = FastAPI(
    title="Peakfuel Morning Page & QuickShelf Analytics",
    description="Executive decision dashboard and AI assistant for Peakfuel Brand Manager",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

STATIC_DIR = Path(__file__).parent / "static"


class AskRequest(BaseModel):
    question: str


@app.on_event("startup")
def startup_event():
    init_db(DB_PATH)


@app.get("/api/health")
def health():
    return {"status": "ok", "db_exists": DB_PATH.exists()}


@app.get("/api/trust-report")
def trust_report():
    """Returns the data quality, coverage audit, and trust checks."""
    try:
        return run_quality_checks(DB_PATH, save_to_db=False)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error running trust audit: {e}")


@app.get("/api/morning-brief")
def morning_brief():
    """Returns yesterday's headline, key takeaway, and baseline comparisons."""
    try:
        return get_morning_brief(DB_PATH, brand="Peakfuel")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error generating morning brief: {e}")


@app.get("/api/daily-visibility")
def daily_visibility():
    """Returns search-volume-weighted 14-day first-screen visibility (organic vs sponsored)."""
    try:
        return get_daily_visibility(DB_PATH, brand="Peakfuel")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error fetching visibility trend: {e}")


@app.get("/api/lost-ground")
def lost_ground():
    """Returns where Peakfuel lost ground and root cause attribution."""
    try:
        return get_lost_ground_breakdown(DB_PATH, brand="Peakfuel")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error fetching lost ground: {e}")


@app.get("/api/stockouts")
def stockouts():
    """Returns active stockout alerts for Peakfuel products."""
    try:
        return get_stockout_alerts(DB_PATH, brand="Peakfuel")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error fetching stockouts: {e}")


@app.get("/api/competitor-watch")
def competitor_watch():
    """Returns competitor movements, slots gained, and timeline."""
    try:
        return get_competitor_watch(DB_PATH, brand="Peakfuel")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error fetching competitor watch: {e}")


@app.post("/api/ask")
def ask_assistant(req: AskRequest):
    """Answers a brand manager query grounded by SQL data."""
    if not req.question or not req.question.strip():
        raise HTTPException(status_code=400, detail="Question cannot be empty.")
    try:
        return ask(req.question, DB_PATH)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error processing question: {e}")


# Serve single-page application frontend
if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
def serve_index():
    index_file = STATIC_DIR / "index.html"
    if index_file.exists():
        return FileResponse(str(index_file))
    return {"message": "Frontend index.html not found in part-2/static"}
