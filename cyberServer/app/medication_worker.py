import base64
import logging
import os
import time
from contextlib import closing
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from uuid import uuid4

from fastapi import Response
from googleapiclient.discovery import build

from app.auth import get_auth_configuration
from app.database import get_connection
from app.google_calendar import get_google_credentials
from app.medications import list_reminders

logger = logging.getLogger(__name__)


# Check due reminders, send critical emails, and schedule the next worker check.
# @returns The number of reminders checked.
def check_medication_reminders() -> int:
    with closing(get_connection()) as connections:
        connection = next(connections)
        reminders = list_reminders(Response(), connection=connection)
        now = datetime.now(timezone.utc)
        checked = 0
        for reminder in reminders:
            if reminder["nextCheckAt"] > now:
                continue
            if reminder["severity"] == 3 and not connection.execute(
                """
                SELECT id FROM medication_deliveries
                WHERE occurrence_id = %(id)s AND channel = 'email' AND severity = 3
                """,
                {"id": reminder["id"]},
            ).fetchone():
                message = EmailMessage()
                message["To"] = ", ".join(filter(None, [
                    get_auth_configuration().allowed_email,
                    os.getenv("MEDICATION_SMS_EMAIL", "").strip(),
                ]))
                message["Subject"] = f"CRITICAL: Take {reminder['medication']['displayName']}"
                message.set_content(
                    f"Medication: {reminder['medication']['displayName']}\n"
                    f"Dose: {reminder['medication']['dosageText']}\n"
                    f"Scheduled: {reminder['scheduledAt'].isoformat()}\n"
                    "This medication reminder is still unanswered after one hour.\n"
                    "Open CyberPlanner and mark Taken, snooze, or disable the schedule."
                )
                gmail = build(
                    "gmail", "v1",
                    credentials=get_google_credentials(connection, ["https://www.googleapis.com/auth/gmail.send"]),
                    cache_discovery=False,
                )
                sent = gmail.users().messages().send(
                    userId="me",
                    body={"raw": base64.urlsafe_b64encode(message.as_bytes()).decode()},
                ).execute()
                connection.execute(
                    """
                    INSERT INTO medication_deliveries (id, occurrence_id, channel, severity, external_id)
                    VALUES (%(delivery_id)s, %(id)s, 'email', 3, %(external_id)s)
                    ON CONFLICT (occurrence_id, channel, severity) DO NOTHING
                    """,
                    {"delivery_id": uuid4(), "id": reminder["id"], "external_id": sent.get("id")},
                )
                connection.commit()
            connection.execute(
                """
                UPDATE medication_occurrences
                SET severity = %(severity)s, next_check_at = %(next_check)s, last_notified_at = %(now)s
                WHERE id = %(id)s AND acknowledged_at IS NULL
                  AND (snoozed_until IS NULL OR snoozed_until <= %(now)s)
                """,
                {
                    "id": reminder["id"],
                    "severity": reminder["severity"],
                    "next_check": now + timedelta(minutes=reminder["schedule"]["recheckMinutes"]),
                    "now": now,
                },
            )
            connection.commit()
            checked += 1
        return checked


# Keep checking reminders until the worker is stopped.
# @returns No value.
def main() -> None:
    logging.basicConfig(level=logging.INFO)
    while True:
        try:
            logger.info("Checked medication reminders: %s due.", check_medication_reminders())
        except Exception:
            logger.exception("Medication alarm worker failed.")
        time.sleep(30)


if __name__ == "__main__":
    main()
