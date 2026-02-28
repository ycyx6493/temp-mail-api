from __future__ import annotations

from dataclasses import dataclass
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser


@dataclass(frozen=True)
class ParsedEmail:
    sender: str
    recipients: list[str]
    subject: str
    text_body: str | None
    html_body: str | None
    raw_source: bytes


def parse_email(raw_source: bytes, sender: str, recipients: list[str]) -> ParsedEmail:
    message = BytesParser(policy=policy.default).parsebytes(raw_source)
    text_body, html_body = _extract_bodies(message)
    subject = (message.get("subject") or "").strip()

    return ParsedEmail(
        sender=sender,
        recipients=recipients,
        subject=subject,
        text_body=text_body,
        html_body=html_body,
        raw_source=raw_source,
    )


def _extract_bodies(message: EmailMessage) -> tuple[str | None, str | None]:
    text_body: str | None = None
    html_body: str | None = None

    for part in message.walk():
        if part.is_multipart():
            continue
        if part.get_content_disposition() == "attachment":
            continue

        content_type = part.get_content_type()
        part_text = _read_part_text(part)
        if content_type == "text/plain" and text_body is None:
            text_body = part_text
        if content_type == "text/html" and html_body is None:
            html_body = part_text

    if text_body is None and html_body is None and not message.is_multipart():
        text_body = _read_part_text(message)
    return text_body, html_body


def _read_part_text(part: EmailMessage) -> str:
    try:
        content = part.get_content()
        return content if isinstance(content, str) else str(content)
    except Exception:
        payload = part.get_payload(decode=True) or b""
        charset = part.get_content_charset() or "utf-8"
        return payload.decode(charset, errors="replace")
