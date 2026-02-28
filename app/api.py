from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
import sqlite3
from typing import Any

from fastapi import APIRouter, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .config import Settings
from .database import Database
from .models import (
    CreateMailboxRequest,
    MailboxResponse,
    MessageDetailResponse,
    MessageSummaryResponse,
)
from .cleanup_service import CleanupService
from .smtp_server import SmtpService

MAILBOX_TOKEN_HEADER = "X-Mailbox-Token"
FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"
FRONTEND_ASSETS_DIR = FRONTEND_DIR / "assets"
FRONTEND_INDEX_PATH = FRONTEND_DIR / "index.html"
router = APIRouter()


def create_app(settings: Settings, start_smtp: bool = True) -> FastAPI:
    app = FastAPI(
        title="Temp Mail API",
        version="1.0.0",
        lifespan=_build_lifespan(settings=settings, start_smtp=start_smtp),
    )
    app.state.settings = settings
    _register_frontend(app)
    app.include_router(router)
    return app


@router.get("/", include_in_schema=False)
def frontend_index() -> FileResponse:
    return FileResponse(FRONTEND_INDEX_PATH)


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.post("/api/mailboxes", response_model=MailboxResponse, status_code=201)
def create_mailbox(payload: CreateMailboxRequest, request: Request) -> MailboxResponse:
    db = _get_db(request)
    settings = _get_settings(request)

    try:
        mailbox = db.create_mailbox(local_part=payload.local_part, domain=settings.mail_domain)
    except sqlite3.IntegrityError as exc:
        raise HTTPException(status_code=409, detail="Mailbox local_part already exists") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return _to_mailbox_response(mailbox)


@router.get("/api/mailboxes/{mailbox_id}/messages", response_model=list[MessageSummaryResponse])
def list_messages(
    mailbox_id: str,
    request: Request,
    x_mailbox_token: str = Header(..., alias=MAILBOX_TOKEN_HEADER),
    limit: int = Query(20, ge=1, le=200),
) -> list[MessageSummaryResponse]:
    db = _get_db(request)
    _assert_mailbox_access(db=db, mailbox_id=mailbox_id, token=x_mailbox_token)
    messages = db.list_messages(mailbox_id=mailbox_id, limit=limit)
    return [_to_message_summary(item) for item in messages]


@router.get("/api/mailboxes/{mailbox_id}/messages/{message_id}", response_model=MessageDetailResponse)
def get_message(
    mailbox_id: str,
    message_id: str,
    request: Request,
    x_mailbox_token: str = Header(..., alias=MAILBOX_TOKEN_HEADER),
) -> MessageDetailResponse:
    db = _get_db(request)
    _assert_mailbox_access(db=db, mailbox_id=mailbox_id, token=x_mailbox_token)
    message = db.get_message(mailbox_id=mailbox_id, message_id=message_id)
    if message is None:
        raise HTTPException(status_code=404, detail="Message not found")
    return _to_message_detail(message)


def _build_lifespan(settings: Settings, start_smtp: bool):
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        db = Database(settings.database_path)
        db.initialize()
        app.state.db = db
        cleanup_service = CleanupService(
            db=db,
            retention_days=settings.retention_days,
            interval_seconds=settings.cleanup_interval_seconds,
        )
        cleanup_service.run_once()
        cleanup_stop_event = asyncio.Event()
        cleanup_task = asyncio.create_task(cleanup_service.run_forever(cleanup_stop_event))
        app.state.cleanup_task = cleanup_task
        smtp_service: SmtpService | None = None

        if start_smtp:
            smtp_service = SmtpService(
                db=db,
                host=settings.smtp_host,
                port=settings.smtp_port,
                domain=settings.mail_domain,
            )
            smtp_service.start()
        app.state.smtp_service = smtp_service

        try:
            yield
        finally:
            cleanup_stop_event.set()
            await cleanup_task
            if smtp_service is not None:
                smtp_service.stop()
            db.close()

    return lifespan


def _register_frontend(app: FastAPI) -> None:
    if not FRONTEND_INDEX_PATH.is_file():
        raise RuntimeError(f"Frontend index file not found: {FRONTEND_INDEX_PATH}")
    if not FRONTEND_ASSETS_DIR.is_dir():
        raise RuntimeError(f"Frontend assets directory not found: {FRONTEND_ASSETS_DIR}")
    app.mount("/assets", StaticFiles(directory=str(FRONTEND_ASSETS_DIR)), name="assets")


def _get_db(request: Request) -> Database:
    db: Database | None = getattr(request.app.state, "db", None)
    if db is None:
        raise RuntimeError("Database not initialized")
    return db


def _get_settings(request: Request) -> Settings:
    settings: Settings | None = getattr(request.app.state, "settings", None)
    if settings is None:
        raise RuntimeError("Settings not initialized")
    return settings


def _assert_mailbox_access(db: Database, mailbox_id: str, token: str) -> dict[str, Any]:
    mailbox = db.get_mailbox(mailbox_id)
    if mailbox is None:
        raise HTTPException(status_code=404, detail="Mailbox not found")
    if mailbox["token"] != token:
        raise HTTPException(status_code=403, detail="Invalid mailbox token")
    return mailbox


def _to_mailbox_response(mailbox: dict[str, Any]) -> MailboxResponse:
    return MailboxResponse(
        id=mailbox["id"],
        address=f"{mailbox['local_part']}@{mailbox['domain']}",
        token=mailbox["token"],
        created_at=_parse_datetime(mailbox["created_at"]),
    )


def _to_message_summary(message: dict[str, Any]) -> MessageSummaryResponse:
    return MessageSummaryResponse(
        id=message["id"],
        sender=message["sender"],
        recipients=message["recipients"],
        subject=message["subject"],
        created_at=_parse_datetime(message["created_at"]),
    )


def _to_message_detail(message: dict[str, Any]) -> MessageDetailResponse:
    return MessageDetailResponse(
        id=message["id"],
        sender=message["sender"],
        recipients=message["recipients"],
        subject=message["subject"],
        text_body=message["text_body"],
        html_body=message["html_body"],
        raw_source=message["raw_source"],
        created_at=_parse_datetime(message["created_at"]),
    )


def _parse_datetime(value: str) -> datetime:
    return datetime.fromisoformat(value)
