"""Langfuse API client wrapper for fetching trace data."""

from __future__ import annotations

import os
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from langfuse.api.client import FernLangfuse


def _truncate(value: Any, max_len: int = 2000) -> Any:
    """Truncate string/dict representations for list views."""
    if value is None:
        return None
    if isinstance(value, str):
        return value[:max_len] + "..." if len(value) > max_len else value
    if isinstance(value, (dict, list)):
        s = str(value)
        if len(s) > max_len:
            return s[:max_len] + "..."
        return value
    return value


def _serialize_observation(obs: Any) -> dict:
    """Convert ObservationsView to a plain dict."""
    return {
        "id": obs.id,
        "type": obs.type,
        "name": obs.name,
        "model": getattr(obs, "model", None),
        "input": _truncate(obs.input),
        "output": _truncate(obs.output),
        "latency": obs.latency,
        "tokens": getattr(obs, "usage_details", None) or {},
        "cost": getattr(obs, "calculated_total_cost", None),
        "parent_id": obs.parent_observation_id,
        "start_time": obs.start_time.isoformat() if obs.start_time else None,
        "end_time": obs.end_time.isoformat() if obs.end_time else None,
        "children": [],
    }


def _build_observation_tree(observations: list) -> list[dict]:
    """Build nested tree from flat observations using parent_observation_id."""
    by_id: dict[str, dict] = {}
    for obs in observations:
        by_id[obs.id] = _serialize_observation(obs)

    roots = []
    for item in by_id.values():
        parent = item.get("parent_id")
        if parent and parent in by_id:
            by_id[parent]["children"].append(item)
        else:
            roots.append(item)

    # Sort children by start_time
    def sort_tree(nodes: list[dict]) -> None:
        nodes.sort(key=lambda n: n.get("start_time") or "")
        for node in nodes:
            if node["children"]:
                sort_tree(node["children"])

    sort_tree(roots)
    return roots


# Simple TTL cache for users list
_cache: dict[str, tuple[float, Any]] = {}
CACHE_TTL = 60  # seconds


class DebugLangfuseClient:
    """Wrapper around FernLangfuse for debug trace viewing."""

    _instance: DebugLangfuseClient | None = None

    def __init__(self) -> None:
        self._client = FernLangfuse(
            base_url=os.getenv("LANGFUSE_BASE_URL", "https://cloud.langfuse.com"),
            username=os.getenv("LANGFUSE_PUBLIC_KEY", ""),
            password=os.getenv("LANGFUSE_SECRET_KEY", ""),
        )

    @classmethod
    def get(cls) -> DebugLangfuseClient:
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def get_environments(self) -> list[str]:
        """Return configured environment names."""
        raw = os.getenv("LANGFUSE_ENVIRONMENTS", "development,test,production")
        return [e.strip() for e in raw.split(",") if e.strip()]

    def get_users(self, days_back: int = 7, environment: str = "development") -> list[dict]:
        """Get distinct users from recent traces."""
        cache_key = f"users:{days_back}:{environment}"
        now = time.time()
        if cache_key in _cache:
            ts, data = _cache[cache_key]
            if now - ts < CACHE_TTL:
                return data

        from_ts = datetime.now(timezone.utc) - timedelta(days=days_back)

        # Paginate through traces (API limit is 100 per page)
        all_traces = []
        page = 1
        max_pages = 5  # up to 500 traces
        while page <= max_pages:
            batch = self._client.trace.list(
                limit=100,
                page=page,
                from_timestamp=from_ts,
                environment=environment,
            )
            all_traces.extend(batch.data)
            if len(batch.data) < 100:
                break
            page += 1

        users: dict[str, dict] = {}
        for trace in all_traces:
            uid = trace.user_id or "unknown"
            if uid not in users:
                users[uid] = {
                    "user_id": uid,
                    "trace_count": 0,
                    "last_active": trace.timestamp.isoformat() if trace.timestamp else None,
                }
            users[uid]["trace_count"] += 1
            # Keep latest timestamp
            if trace.timestamp:
                current = users[uid]["last_active"]
                trace_ts = trace.timestamp.isoformat()
                if current is None or trace_ts > current:
                    users[uid]["last_active"] = trace_ts

        result = sorted(users.values(), key=lambda u: u["last_active"] or "", reverse=True)
        _cache[cache_key] = (now, result)
        return result

    def get_user_traces(
        self, user_id: str, limit: int = 100, environment: str = "development"
    ) -> dict:
        """Get traces for a user, grouped by session_id."""
        # Paginate (API max 100 per page)
        all_traces = []
        page = 1
        remaining = limit
        while remaining > 0:
            page_limit = min(remaining, 100)
            batch = self._client.trace.list(
                user_id=user_id,
                limit=page_limit,
                page=page,
                environment=environment,
                order_by="timestamp.DESC",
            )
            all_traces.extend(batch.data)
            if len(batch.data) < page_limit:
                break
            remaining -= len(batch.data)
            page += 1

        sessions: dict[str, list[dict]] = {}
        for trace in all_traces:
            sid = trace.session_id or "no-session"
            if sid not in sessions:
                sessions[sid] = []
            sessions[sid].append({
                "id": trace.id,
                "name": trace.name,
                "input": _truncate(trace.input, 500),
                "output": _truncate(trace.output, 500),
                "timestamp": trace.timestamp.isoformat() if trace.timestamp else None,
                "tags": trace.tags or [],
            })

        # Sort traces within each session by timestamp (newest first)
        for sid in sessions:
            sessions[sid].sort(key=lambda t: t["timestamp"] or "", reverse=True)

        # Build session list sorted by latest trace
        session_list = []
        for sid, trace_list in sessions.items():
            session_list.append({
                "session_id": sid,
                "trace_count": len(trace_list),
                "latest": trace_list[0]["timestamp"] if trace_list else None,
                "traces": trace_list,
            })
        session_list.sort(key=lambda s: s["latest"] or "", reverse=True)

        return {"user_id": user_id, "sessions": session_list}

    def get_trace_detail(self, trace_id: str) -> dict:
        """Get full trace with observation tree."""
        trace = self._client.trace.get(trace_id=trace_id)

        return {
            "id": trace.id,
            "name": trace.name,
            "input": trace.input,
            "output": trace.output,
            "session_id": trace.session_id,
            "user_id": trace.user_id,
            "timestamp": trace.timestamp.isoformat() if trace.timestamp else None,
            "latency": trace.latency,
            "total_cost": trace.total_cost,
            "tags": trace.tags or [],
            "observations": _build_observation_tree(trace.observations or []),
        }
