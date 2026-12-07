from collections.abc import Mapping
from datetime import datetime, timedelta

import psycopg
from fastapi import APIRouter, HTTPException, Query
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import Resource, build

from app.auth import decrypt_refresh_token, get_auth_configuration
from app.google_connection import read_google_connection

router = APIRouter(prefix="/api/calendar", tags=["calendar"])


# Load credentials for an authenticated Google API from the saved connection.
# @param connection - The database connection containing the saved refresh token.
# @param scopes - Google permissions needed by the API.
# @returns The authenticated Google credentials.
def get_google_credentials(connection: psycopg.Connection, scopes: list[str]) -> Credentials:
    configuration = get_auth_configuration()
    google_connection = read_google_connection(connection)
    if not google_connection:
        raise RuntimeError("Connect your Google account before using Google sync.")
    if str(google_connection["email"]).lower() != configuration.allowed_email:
        raise RuntimeError(
            "The stored Google connection does not match the configured account. "
            "Sign in again."
        )

    return Credentials(
        token=None,
        refresh_token=decrypt_refresh_token(
            str(google_connection["encrypted_refresh_token"])
        ),
        token_uri="https://oauth2.googleapis.com/token",
        client_id=configuration.client_id,
        client_secret=configuration.client_secret,
        scopes=scopes,
    )


# Build an authenticated Calendar API client from the saved Google connection.
# @param connection - The database connection containing the saved refresh token.
# @returns The authenticated Google Calendar API v3 service.
def get_google_calendar_client(connection: psycopg.Connection) -> Resource:
    return build(
        "calendar", "v3",
        credentials=get_google_credentials(connection, ["https://www.googleapis.com/auth/calendar.events"]),
        cache_discovery=False,
    )


# Create a recurring medication reminder in the authenticated user's calendar.
# @param schedule - Medication details and duration used for the event.
# @param start_time - The first reminder time in the schedule's timezone.
# @param recurrence_rule - The Google Calendar recurrence rule for the reminder.
# @param connection - The database connection containing the saved refresh token.
# @returns The ID Google assigned to the calendar event.
def create_google_calendar_event(
    schedule: Mapping[str, object],
    start_time: datetime,
    recurrence_rule: str,
    connection: psycopg.Connection,
) -> str:
    calendar = get_google_calendar_client(connection)
    created_event = calendar.events().insert(
        calendarId="primary",
        body={
            "summary": f"Take {schedule['medication_display_name']}",
            "description": (
                f"{schedule['medication_dosage_text']}\n"
                f"{schedule['medication_instructions']}"
            ),
            "start": {
                "dateTime": start_time.isoformat(),
                "timeZone": schedule["time_zone"],
            },
            "end": {
                "dateTime": (
                    start_time + timedelta(minutes=int(schedule["duration_minutes"]))
                ).isoformat(),
                "timeZone": schedule["time_zone"],
            },
            "recurrence": [recurrence_rule],
            "reminders": {
                "useDefault": False,
                "overrides": [
                    {"method": "popup", "minutes": 30},
                    {"method": "popup", "minutes": 10},
                    {"method": "popup", "minutes": 0},
                    {"method": "email", "minutes": 0},
                ],
            },
        },
    ).execute()
    event_id = created_event.get("id")
    if not event_id:
        raise RuntimeError("Google did not return the medication event ID.")
    return event_id


# Load Google Calendar event data for an inclusive planner range.
# @param start - The first calendar date from the query.
# @param end - The final calendar date from the query.
# @returns Calendars, events, and unavailable-calendar information.
@router.get("")
def list_calendar_events(start: str = Query(), end: str = Query()) -> dict[str, object]:
    raise HTTPException(status_code=501, detail="Google Calendar reads are not implemented.")


# Create a Google Calendar event.
# @param calendar_id - The writable calendar ID from the URL.
# @param body - The validated event fields.
# @returns A creation notification.
@router.post("/{calendar_id}/events", status_code=201)
def create_calendar_event(
    calendar_id: str, body: dict[str, object]
) -> dict[str, str]:
    raise HTTPException(status_code=501, detail="Google Calendar creation is not implemented.")


# Update one event occurrence with optimistic concurrency.
# @param calendar_id - The calendar ID from the URL.
# @param event_id - The event or occurrence ID from the URL.
# @param body - The validated event fields and existing etag.
# @returns An update notification.
@router.patch("/{calendar_id}/events/{event_id}")
def update_calendar_event(
    calendar_id: str, event_id: str, body: dict[str, object]
) -> dict[str, str]:
    raise HTTPException(status_code=501, detail="Google Calendar updates are not implemented.")
