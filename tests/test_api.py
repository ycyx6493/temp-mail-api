from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import smtplib
import time
from email.message import EmailMessage

from fastapi.testclient import TestClient

from app.api import create_app
from app.config import Settings

SMTP_TEST_PORT = 2627
MAX_MESSAGE_POLL_ATTEMPTS = 20
MESSAGE_POLL_INTERVAL_SECONDS = 0.1


def _settings_for_test(database_path: Path, smtp_port: int = 2626) -> Settings:
    return Settings(
        mail_domain="temp.local",
        smtp_host="127.0.0.1",
        smtp_port=smtp_port,
        api_host="127.0.0.1",
        api_port=8001,
        database_path=database_path,
        retention_days=7,
        cleanup_interval_seconds=3600,
    )


def test_create_mailbox(tmp_path: Path) -> None:
    settings = _settings_for_test(tmp_path / "test.db")
    app = create_app(settings=settings, start_smtp=False)

    with TestClient(app) as client:
        response = client.post("/api/mailboxes", json={})
        assert response.status_code == 201
        body = response.json()
        assert body["id"]
        assert body["token"]
        assert body["address"].endswith("@temp.local")


def test_duplicate_local_part_returns_409(tmp_path: Path) -> None:
    settings = _settings_for_test(tmp_path / "test.db")
    app = create_app(settings=settings, start_smtp=False)

    with TestClient(app) as client:
        first = client.post("/api/mailboxes", json={"local_part": "demo"})
        second = client.post("/api/mailboxes", json={"local_part": "demo"})

        assert first.status_code == 201
        assert second.status_code == 409


def test_list_and_get_message(tmp_path: Path) -> None:
    settings = _settings_for_test(tmp_path / "test.db")
    app = create_app(settings=settings, start_smtp=False)

    with TestClient(app) as client:
        created = client.post("/api/mailboxes", json={"local_part": "inbox"})
        mailbox = created.json()
        mailbox_id = mailbox["id"]
        token = mailbox["token"]
        address = mailbox["address"]

        app.state.db.insert_message(
            mailbox_id=mailbox_id,
            sender="sender@example.com",
            recipients=[address],
            subject="hello",
            text_body="body",
            html_body=None,
            raw_source=b"Subject: hello\n\nbody",
        )

        list_resp = client.get(
            f"/api/mailboxes/{mailbox_id}/messages",
            headers={"X-Mailbox-Token": token},
        )
        assert list_resp.status_code == 200
        messages = list_resp.json()
        assert len(messages) == 1
        message_id = messages[0]["id"]

        detail_resp = client.get(
            f"/api/mailboxes/{mailbox_id}/messages/{message_id}",
            headers={"X-Mailbox-Token": token},
        )
        assert detail_resp.status_code == 200
        assert detail_resp.json()["text_body"] == "body"

        denied_resp = client.get(
            f"/api/mailboxes/{mailbox_id}/messages",
            headers={"X-Mailbox-Token": "bad-token"},
        )
        assert denied_resp.status_code == 403


def test_receive_via_smtp_and_fetch_via_api(tmp_path: Path) -> None:
    settings = _settings_for_test(tmp_path / "test.db", smtp_port=SMTP_TEST_PORT)
    app = create_app(settings=settings, start_smtp=True)

    with TestClient(app) as client:
        created = client.post("/api/mailboxes", json={"local_part": "smtpbox"})
        mailbox = created.json()
        mailbox_id = mailbox["id"]
        token = mailbox["token"]
        address = mailbox["address"]

        _send_test_mail(address=address, smtp_port=SMTP_TEST_PORT)
        messages = _wait_for_messages(client=client, mailbox_id=mailbox_id, token=token)
        assert len(messages) == 1
        assert messages[0]["subject"] == "SMTP Integration"


def test_frontend_assets_served(tmp_path: Path) -> None:
    settings = _settings_for_test(tmp_path / "test.db")
    app = create_app(settings=settings, start_smtp=False)

    with TestClient(app) as client:
        html = client.get("/")
        assert html.status_code == 200
        assert "临时邮箱收件台" in html.text
        assert "mailboxSwitcher" in html.text

        css = client.get("/assets/styles.css")
        assert css.status_code == 200
        assert "--accent-0" in css.text

        js = client.get("/assets/app.js")
        assert js.status_code == 200
        assert "switchMailbox" in js.text
        assert "findMailboxByLocalPart" in js.text

        store_js = client.get("/assets/mailbox_store.js")
        assert store_js.status_code == 200
        assert "restoreMailboxState" in store_js.text


def test_cleanup_expired_mailboxes_and_messages(tmp_path: Path) -> None:
    settings = _settings_for_test(tmp_path / "test.db")
    app = create_app(settings=settings, start_smtp=False)

    with TestClient(app) as client:
        response = client.post("/api/mailboxes", json={"local_part": "expired"})
        assert response.status_code == 201
        mailbox = response.json()

        app.state.db.insert_message(
            mailbox_id=mailbox["id"],
            sender="sender@example.com",
            recipients=[mailbox["address"]],
            subject="old",
            text_body="expired body",
            html_body=None,
            raw_source=b"Subject: old\\n\\nexpired body",
        )

        past_cutoff = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
        no_delete = app.state.db.cleanup_expired_data(cutoff_iso=past_cutoff)
        assert no_delete["deleted_mailboxes"] == 0
        assert app.state.db.get_mailbox(mailbox["id"]) is not None

        future_cutoff = (datetime.now(timezone.utc) + timedelta(seconds=1)).isoformat()
        deleted = app.state.db.cleanup_expired_data(cutoff_iso=future_cutoff)
        assert deleted["deleted_mailboxes"] >= 1
        assert app.state.db.get_mailbox(mailbox["id"]) is None
        assert app.state.db.list_messages(mailbox["id"]) == []


def _send_test_mail(address: str, smtp_port: int) -> None:
    message = EmailMessage()
    message["Subject"] = "SMTP Integration"
    message["From"] = "sender@example.com"
    message["To"] = address
    message.set_content("smtp-body")

    with smtplib.SMTP("127.0.0.1", smtp_port) as smtp:
        smtp.send_message(message)


def _wait_for_messages(client: TestClient, mailbox_id: str, token: str) -> list[dict]:
    endpoint = f"/api/mailboxes/{mailbox_id}/messages"
    headers = {"X-Mailbox-Token": token}
    for _ in range(MAX_MESSAGE_POLL_ATTEMPTS):
        response = client.get(endpoint, headers=headers)
        assert response.status_code == 200
        payload = response.json()
        if payload:
            return payload
        time.sleep(MESSAGE_POLL_INTERVAL_SECONDS)
    raise AssertionError("No messages received from SMTP within wait window")
