from __future__ import annotations

from typing import Any

from aiosmtpd.controller import Controller
from aiosmtpd.smtp import Envelope, Session

from .database import Database
from .mail_parser import parse_email


class MailHandler:
    def __init__(self, db: Database, domain: str):
        self._db = db
        self._domain = domain.lower()

    async def handle_DATA(self, server: Any, session: Session, envelope: Envelope) -> str:  # noqa: N802
        raw_source = envelope.content or b""
        parsed = parse_email(
            raw_source=raw_source,
            sender=(envelope.mail_from or ""),
            recipients=list(envelope.rcpt_tos),
        )

        accepted_count = 0
        for recipient in envelope.rcpt_tos:
            mailbox = self._resolve_mailbox(recipient)
            if mailbox is None:
                continue
            self._db.insert_message(
                mailbox_id=mailbox["id"],
                sender=parsed.sender,
                recipients=parsed.recipients,
                subject=parsed.subject,
                text_body=parsed.text_body,
                html_body=parsed.html_body,
                raw_source=parsed.raw_source,
            )
            accepted_count += 1

        if accepted_count == 0:
            return "550 No mailbox found for recipients"
        return "250 Message accepted"

    def _resolve_mailbox(self, recipient: str) -> dict[str, Any] | None:
        local_part, domain = _split_email_address(recipient)
        if domain != self._domain:
            return None
        return self._db.get_mailbox_by_local_part(local_part, domain)


class SmtpService:
    def __init__(self, db: Database, host: str, port: int, domain: str):
        handler = MailHandler(db=db, domain=domain)
        self._controller = Controller(handler=handler, hostname=host, port=port)

    def start(self) -> None:
        self._controller.start()

    def stop(self) -> None:
        self._controller.stop()


def _split_email_address(address: str) -> tuple[str, str]:
    cleaned = address.strip().strip("<>").lower()
    if "@" not in cleaned:
        raise ValueError(f"Invalid email address: {address}")
    local_part, domain = cleaned.split("@", 1)
    if not local_part or not domain:
        raise ValueError(f"Invalid email address: {address}")
    return local_part, domain
