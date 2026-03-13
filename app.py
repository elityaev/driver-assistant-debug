"""Debug Trace Viewer — lightweight FastAPI app for viewing Langfuse traces."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import HTMLResponse

load_dotenv()

app = FastAPI(title="Debug Trace Viewer")


# --- Auth ---


async def verify_token(authorization: str = Header()) -> None:
    """Validate Bearer token from Authorization header."""
    token = os.getenv("AUTH_TOKEN", "")
    if not token:
        raise HTTPException(500, "AUTH_TOKEN not configured")
    if not authorization.startswith("Bearer "):
        raise HTTPException(401, "Invalid authorization header")
    if authorization[7:] != token:
        raise HTTPException(401, "Invalid token")


# --- Endpoints ---


@app.get("/", response_class=HTMLResponse)
async def index():
    """Serve the single-page debug UI."""
    html_path = Path(__file__).parent / "templates" / "index.html"
    return HTMLResponse(html_path.read_text(encoding="utf-8"))


@app.get("/api/environments")
async def get_environments(_: None = Depends(verify_token)):
    """Return available Langfuse environments."""
    from langfuse_client import DebugLangfuseClient

    client = DebugLangfuseClient.get()
    return {"environments": client.get_environments()}


@app.get("/api/users")
async def list_users(
    env: str = Query(default="development"),
    days_back: int = Query(default=7, ge=1, le=30),
    _: None = Depends(verify_token),
):
    """List distinct users from recent traces."""
    from langfuse_client import DebugLangfuseClient

    client = DebugLangfuseClient.get()
    return client.get_users(days_back=days_back, environment=env)


@app.get("/api/users/{user_id}/sessions")
async def get_user_sessions(
    user_id: str,
    env: str = Query(default="development"),
    limit: int = Query(default=100, ge=1, le=500),
    _: None = Depends(verify_token),
):
    """Get traces for a user grouped by session."""
    from langfuse_client import DebugLangfuseClient

    client = DebugLangfuseClient.get()
    return client.get_user_traces(user_id=user_id, limit=limit, environment=env)


@app.get("/api/traces/{trace_id}")
async def get_trace_detail(
    trace_id: str,
    _: None = Depends(verify_token),
):
    """Get full trace with observation tree."""
    from langfuse_client import DebugLangfuseClient

    client = DebugLangfuseClient.get()
    return client.get_trace_detail(trace_id=trace_id)
