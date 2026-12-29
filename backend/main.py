"""FastAPI application entry point with CORS, rate limit, size limit, and startup loading."""

from __future__ import annotations

import time
from collections import defaultdict
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from backend.api.routes import router
from backend.config import settings
from backend.planner.artifact_store import artifact_store

MAX_BODY_BYTES = 1_000_000  # 1 MB
RATE_LIMIT_PER_MIN = 60
_ip_hits: dict[str, list[float]] = defaultdict(list)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    artifact_store.load()
    yield


app = FastAPI(title="Spend It Right API", version="1.2.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.allowed_origins),
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)


@app.middleware("http")
async def enforce_limits(request: Request, call_next):
    content_length = request.headers.get("content-length")
    if content_length and int(content_length) > MAX_BODY_BYTES:
        return JSONResponse(
            status_code=413,
            content={"code": "PAYLOAD_TOO_LARGE", "message": "Request body exceeds 1 MB limit."},
        )

    client_ip = request.client.host if request.client else "unknown"
    now = time.time()
    recent = [t for t in _ip_hits[client_ip] if now - t < 60.0]
    if len(recent) >= RATE_LIMIT_PER_MIN:
        return JSONResponse(
            status_code=429,
            content={"code": "RATE_LIMITED", "message": "Too many requests; please wait a minute."},
        )
    recent.append(now)
    _ip_hits[client_ip] = recent
    return await call_next(request)


app.include_router(router)
