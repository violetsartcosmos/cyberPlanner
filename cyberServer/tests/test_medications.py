from contextlib import nullcontext
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

import pytest
import psycopg
from fastapi.testclient import TestClient

from app.main import app
from app.database import get_connection
from app.google_calendar import create_google_calendar_event, get_google_calendar_client
from app.medications import create_medication_reminders, medication_recurrence_rule
from app.session import require_sign_in


# Override medication authentication with an allowed local test account.
# @returns The configured test email.
def signed_in_email() -> str:
    return "planner@example.test"


def test_medication_skeleton_requires_sign_in():
    response = TestClient(app).get("/api/medications")

    assert response.status_code == 401
    assert response.headers["cache-control"] == "no-store"


def test_medication_skeleton_preserves_every_node_route():
    expected_routes = {
        ("GET", "/api/medications"),
        ("PATCH", "/api/medications/{medication_id}"),
        ("DELETE", "/api/medications/{medication_id}"),
        ("POST", "/api/medications/schedules"),
        ("PATCH", "/api/medications/schedules/{schedule_id}"),
        ("DELETE", "/api/medications/schedules/{schedule_id}"),
        ("POST", "/api/medications/schedules/{schedule_id}/google"),
        ("GET", "/api/medications/reminders"),
        ("POST", "/api/medications/{medication_id}/doses"),
        ("PATCH", "/api/medications/occurrences/{occurrence_id}"),
        ("POST", "/api/medications/occurrences/{occurrence_id}/deliveries"),
    }
    actual_routes = {
        (method.upper(), path)
        for path, operations in app.openapi()["paths"].items()
        for method in operations
    }

    assert expected_routes <= actual_routes


def test_list_medications_returns_stored_rows():
    class FakeConnection:
        def execute(self, query):
            return self

        def fetchall(self):
            return [{"id": "medication-id", "schedules": []}]

    app.dependency_overrides[require_sign_in] = signed_in_email
    app.dependency_overrides[get_connection] = lambda: FakeConnection()
    try:
        response = TestClient(app).get("/api/medications")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == [{"id": "medication-id", "schedules": []}]


@pytest.mark.parametrize(
    ("frequency", "interval_minutes", "repeat_days", "expected"),
    [
        ("daily", None, [], "RRULE:FREQ=DAILY"),
        ("every_other_day", None, [], "RRULE:FREQ=DAILY;INTERVAL=2"),
        ("weekly", None, [0, 2, 6], "RRULE:FREQ=WEEKLY;BYDAY=SU,TU,SA"),
        ("interval", 30, [], "RRULE:FREQ=MINUTELY;INTERVAL=30"),
    ],
)
@pytest.mark.parametrize("end_date", [None, date(2026, 12, 31)])
def test_medication_recurrence_rule(frequency, interval_minutes, repeat_days, expected, end_date):
    schedule = {
        "frequency": frequency,
        "interval_minutes": interval_minutes,
        "repeat_days": repeat_days,
        "end_date": end_date,
    }
    if end_date:
        expected += ";UNTIL=20261231T235959Z"

    assert medication_recurrence_rule(schedule) == expected


def test_create_schedule_persists_end_date_and_duration():
    class FakeCursor:
        def __init__(self, row):
            self.row = row

        def fetchone(self):
            return self.row

    class FakeConnection:
        def __init__(self):
            self.statements = []
            self.committed = False

        def execute(self, query, parameters):
            self.statements.append((query, parameters))
            if query.startswith("SELECT"):
                return FakeCursor({"id": "medication-id"})
            return FakeCursor(
                {
                    "id": "schedule-id",
                    "endDate": date(2026, 12, 31),
                    "durationMinutes": 25,
                }
            )

        def commit(self):
            self.committed = True

    connection = FakeConnection()
    app.dependency_overrides[require_sign_in] = signed_in_email
    app.dependency_overrides[get_connection] = lambda: connection
    try:
        response = TestClient(app).post(
            "/api/medications/schedules",
            json={
                "medicationId": "medication-id",
                "name": "Morning dose",
                "frequency": "daily",
                "intervalMinutes": None,
                "repeatDays": [],
                "localTime": "06:00",
                "timeZone": "America/Chicago",
                "startDate": "2026-12-05",
                "endDate": "2026-12-31",
                "durationMinutes": 25,
                "severity": 1,
                "recheckMinutes": 15,
                "sound": "default",
                "enabled": False,
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 201
    assert response.json()["endDate"] == "2026-12-31"
    assert response.json()["durationMinutes"] == 25
    assert connection.statements[1][1]["endDate"] == date(2026, 12, 31)
    assert connection.statements[1][1]["durationMinutes"] == 25
    assert "INSERT INTO medication_schedules" in connection.statements[1][0]
    assert connection.committed


def test_create_schedule_surfaces_a_database_duration_error():
    durations = []

    class FakeConnection:
        def execute(self, query, parameters):
            if query.startswith("SELECT"):
                return self
            durations.append(parameters["durationMinutes"])
            raise psycopg.errors.CheckViolation("Invalid duration")

        def fetchone(self):
            return {"id": "medication-id"}

    app.dependency_overrides[require_sign_in] = signed_in_email
    app.dependency_overrides[get_connection] = lambda: FakeConnection()
    try:
        response = TestClient(app, raise_server_exceptions=False).post(
            "/api/medications/schedules",
            json={
                "medicationId": "medication-id",
                "startDate": "2026-12-05",
                "endDate": None,
                "durationMinutes": 0,
                "enabled": False,
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 500
    assert durations == [0]


def test_create_schedule_rejects_a_missing_end_date():
    class FakeConnection:
        def __init__(self):
            self.statements = []

        def execute(self, query, parameters):
            self.statements.append((query, parameters))

    connection = FakeConnection()
    app.dependency_overrides[require_sign_in] = signed_in_email
    app.dependency_overrides[get_connection] = lambda: connection
    try:
        response = TestClient(app).post(
            "/api/medications/schedules",
            json={
                "medicationId": "medication-id",
                "name": "Morning dose",
                "frequency": "daily",
                "durationMinutes": 25,
                "startDate": "2026-12-05",
                "endDate": "",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 400
    assert response.json()["error"] == "Choose an end date or select repeat indefinitely."
    assert connection.statements == []


def test_create_schedule_accepts_null_end_date_for_indefinite_recurrence():
    class FakeCursor:
        def __init__(self, row):
            self.row = row

        def fetchone(self):
            return self.row

    class FakeConnection:
        def __init__(self):
            self.statements = []

        def execute(self, query, parameters):
            self.statements.append((query, parameters))
            if query.startswith("SELECT"):
                return FakeCursor({"id": "medication-id"})
            return FakeCursor({"id": "schedule-id", "endDate": None})

        def commit(self):
            pass

    connection = FakeConnection()
    app.dependency_overrides[require_sign_in] = signed_in_email
    app.dependency_overrides[get_connection] = lambda: connection
    try:
        response = TestClient(app).post(
            "/api/medications/schedules",
            json={
                "medicationId": "medication-id",
                "name": "Morning dose",
                "frequency": "daily",
                "intervalMinutes": None,
                "repeatDays": [],
                "localTime": "06:00",
                "timeZone": "America/Chicago",
                "startDate": "2026-12-05",
                "endDate": None,
                "durationMinutes": 25,
                "severity": 1,
                "recheckMinutes": 15,
                "sound": "default",
                "enabled": False,
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 201
    assert response.json()["endDate"] is None
    assert connection.statements[1][1]["endDate"] is None


@pytest.mark.parametrize(
    ("frequency", "start_date", "repeat_days", "expected"),
    [
        ("daily", date(2026, 3, 7), [], ["2026-03-08T08:30:00+00:00", "2026-03-09T07:30:00+00:00"]),
        ("every_other_day", date(2026, 3, 6), [], ["2026-03-08T08:30:00+00:00"]),
        ("weekly", date(2026, 3, 7), [0, 1], ["2026-03-08T08:30:00+00:00", "2026-03-09T07:30:00+00:00"]),
    ],
)
def test_calendar_reminders_follow_local_days_across_clock_change(frequency, start_date, repeat_days, expected):
    class FakeConnection:
        def __init__(self):
            self.inserted = []

        def execute(self, query, parameters=None):
            if parameters:
                self.inserted.append(parameters["scheduled_at"].astimezone(timezone.utc).isoformat())
            return self

        def fetchall(self):
            return [{
                "id": "schedule-id", "medication_id": "medication-id",
                "frequency": frequency, "start_date": start_date, "end_date": date(2026, 3, 9),
                "local_time": "02:30", "time_zone": "America/Chicago",
                "interval_minutes": None, "repeat_days": repeat_days, "severity": 1,
            }]

        def commit(self):
            pass

    connection = FakeConnection()
    create_medication_reminders(
        connection, datetime(2026, 3, 8, 8, 30, tzinfo=timezone.utc),
        datetime(2026, 3, 9, 7, 30, tzinfo=timezone.utc),
    )
    assert connection.inserted == expected


def test_old_interval_reminders_keep_their_anchor_and_include_window_boundaries():
    class FakeConnection:
        def __init__(self):
            self.inserted = []

        def execute(self, query, parameters=None):
            if parameters:
                self.inserted.append(parameters["scheduled_at"])
            return self

        def fetchall(self):
            return [{
                "id": "schedule-id", "medication_id": "medication-id",
                "frequency": "interval", "start_date": date(2020, 1, 1), "end_date": None,
                "local_time": "06:00", "time_zone": "America/Chicago",
                "interval_minutes": 15, "repeat_days": [], "severity": 1,
            }]

        def commit(self):
            pass

    connection = FakeConnection()
    create_medication_reminders(
        connection, datetime(2026, 3, 8, 8, 0, tzinfo=timezone.utc),
        datetime(2026, 3, 8, 8, 30, tzinfo=timezone.utc),
    )
    assert connection.inserted == [
        datetime(2026, 3, 8, 8, 0, tzinfo=timezone.utc),
        datetime(2026, 3, 8, 8, 15, tzinfo=timezone.utc),
        datetime(2026, 3, 8, 8, 30, tzinfo=timezone.utc),
    ]


def test_interval_reminders_stop_at_local_end_time():
    class FakeConnection:
        def __init__(self):
            self.inserted = []

        def execute(self, query, parameters=None):
            if parameters:
                self.inserted.append(parameters["scheduled_at"])
            return self

        def fetchall(self):
            return [{
                "id": "schedule-id", "medication_id": "medication-id",
                "frequency": "interval", "start_date": date(2026, 3, 7), "end_date": date(2026, 3, 8),
                "local_time": "01:30", "time_zone": "America/Chicago",
                "interval_minutes": 60, "repeat_days": [], "severity": 1,
            }]

        def commit(self):
            pass

    connection = FakeConnection()
    create_medication_reminders(
        connection, datetime(2026, 3, 8, 6, 30, tzinfo=timezone.utc),
        datetime(2026, 3, 8, 9, 30, tzinfo=timezone.utc),
    )
    assert connection.inserted == [
        datetime(2026, 3, 8, 6, 30, tzinfo=timezone.utc),
        datetime(2026, 3, 8, 7, 30, tzinfo=timezone.utc),
    ]


def test_recording_a_dose_acknowledges_the_occurrence_and_decrements_stock():
    class FakeConnection:
        def __init__(self):
            self.statements = []

        def transaction(self):
            return nullcontext()

        def execute(self, query, parameters):
            self.statements.append((query, parameters))
            self.query = query
            return self

        def fetchone(self):
            if "FROM medications" in self.query:
                return {"id": "medication-id"}
            if "FROM medication_occurrences" in self.query:
                return {"medication_id": "medication-id"}
            if "FROM medication_doses" in self.query:
                return None
            if "FROM medication_refills" in self.query:
                return {"units_per_dose": 2}
            return {"id": "dose-id", "takenAt": datetime(2026, 3, 8, tzinfo=timezone.utc), "quantity": 2}

        def commit(self):
            pass

    connection = FakeConnection()
    app.dependency_overrides[require_sign_in] = signed_in_email
    app.dependency_overrides[get_connection] = lambda: connection
    try:
        response = TestClient(app).post(
            "/api/medications/medication-id/doses", json={"occurrenceId": "occurrence-id"}
        )
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 201
    assert response.json()["quantity"] == 2
    assert connection.statements[-2][1]["quantity"] == 2
    assert connection.statements[-1][1]["id"] == "occurrence-id"


def test_recording_an_existing_dose_does_not_change_stock():
    class FakeConnection:
        def __init__(self):
            self.statements = []

        def transaction(self):
            return nullcontext()

        def execute(self, query, parameters):
            self.statements.append(query)
            self.query = query
            return self

        def fetchone(self):
            if "FROM medication_occurrences" in self.query:
                return {"medication_id": "medication-id"}
            return {"id": "existing-id"}

    connection = FakeConnection()
    app.dependency_overrides[require_sign_in] = signed_in_email
    app.dependency_overrides[get_connection] = lambda: connection
    try:
        response = TestClient(app).post(
            "/api/medications/medication-id/doses", json={"occurrenceId": "occurrence-id"}
        )
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 409
    assert not any("UPDATE medication_refills" in query for query in connection.statements)


def test_worker_sends_critical_email_only_once(monkeypatch):
    from app import medication_worker
    from app.auth import AuthConfiguration

    reminder = {
        "id": "occurrence-id",
        "scheduledAt": datetime(2026, 1, 1, tzinfo=timezone.utc),
        "nextCheckAt": datetime(2026, 1, 1, tzinfo=timezone.utc),
        "severity": 3,
        "medication": {"displayName": "Medication", "dosageText": "10 mg"},
        "schedule": {"recheckMinutes": 15},
    }

    class FakeConnection:
        def __init__(self):
            self.delivery = None

        def execute(self, query, parameters):
            if "INSERT INTO medication_deliveries" in query:
                self.delivery = parameters
            return self

        def fetchone(self):
            return self.delivery

        def commit(self):
            pass

    class FakeGmail:
        def __init__(self):
            self.sent = []

        def users(self):
            return self

        def messages(self):
            return self

        def send(self, **parameters):
            self.sent.append(parameters)
            return self

        def execute(self):
            return {"id": "message-id"}

    connection = FakeConnection()
    gmail = FakeGmail()
    monkeypatch.setattr(medication_worker, "get_connection", lambda: (item for item in [connection]))
    monkeypatch.setattr(medication_worker, "list_reminders", lambda response, connection: [reminder])
    monkeypatch.setattr(medication_worker, "get_google_credentials", lambda connection, scopes: object())
    monkeypatch.setattr(medication_worker, "build", lambda *args, **kwargs: gmail)
    monkeypatch.setattr(
        medication_worker, "get_auth_configuration",
        lambda: AuthConfiguration("client", "secret", "callback", "planner@example.test", b"x" * 32),
    )
    monkeypatch.setenv("MEDICATION_SMS_EMAIL", "555@example.test")
    assert medication_worker.check_medication_reminders() == 1
    assert medication_worker.check_medication_reminders() == 1
    assert len(gmail.sent) == 1
    assert connection.delivery["external_id"] == "message-id"


def test_google_calendar_client_uses_the_saved_refresh_token(monkeypatch):
    from app import google_calendar
    from app.auth import AuthConfiguration

    configuration = AuthConfiguration(
        client_id="client-id",
        client_secret="client-secret",
        redirect_uri="https://example.test/callback",
        allowed_email="planner@example.test",
        token_encryption_key=b"x" * 32,
    )
    monkeypatch.setattr(google_calendar, "get_auth_configuration", lambda: configuration)
    monkeypatch.setattr(
        google_calendar,
        "read_google_connection",
        lambda connection: {
            "email": "PLANNER@example.test",
            "encrypted_refresh_token": "encrypted-refresh-token",
        },
    )
    monkeypatch.setattr(
        google_calendar, "decrypt_refresh_token", lambda value: "refresh-token"
    )
    captured = {}
    monkeypatch.setattr(
        google_calendar,
        "build",
        lambda *args, **kwargs: captured.update(
            {"args": args, "kwargs": kwargs}
        )
        or "calendar-client",
    )

    calendar_client = get_google_calendar_client(object())

    assert calendar_client == "calendar-client"
    assert captured["args"] == ("calendar", "v3")
    credentials = captured["kwargs"]["credentials"]
    assert credentials.refresh_token == "refresh-token"
    assert credentials.token_uri == "https://oauth2.googleapis.com/token"
    assert credentials.client_id == "client-id"
    assert credentials.client_secret == "client-secret"
    assert captured["kwargs"]["cache_discovery"] is False


def test_create_google_calendar_event_sends_schedule_and_reminders(monkeypatch):
    from app import google_calendar

    captured = {}

    class FakeEvents:
        def insert(self, *, calendarId, body):
            captured["calendar_id"] = calendarId
            captured["body"] = body
            return self

        def execute(self):
            return {"id": "google-event-id"}

    class FakeCalendar:
        def events(self):
            return FakeEvents()

    monkeypatch.setattr(
        google_calendar, "get_google_calendar_client", lambda connection: FakeCalendar()
    )
    schedule = {
        "medication_display_name": "Medication",
        "medication_dosage_text": "10 mg",
        "medication_instructions": "Take with food",
        "time_zone": "America/Chicago",
        "duration_minutes": 25,
    }
    start_time = datetime(2026, 12, 5, 9, 0, tzinfo=ZoneInfo("America/Chicago"))

    event_id = create_google_calendar_event(
        schedule, start_time, "RRULE:FREQ=DAILY", object()
    )

    assert event_id == "google-event-id"
    assert captured["calendar_id"] == "primary"
    assert captured["body"] == {
        "summary": "Take Medication",
        "description": "10 mg\nTake with food",
        "start": {
            "dateTime": "2026-12-05T09:00:00-06:00",
            "timeZone": "America/Chicago",
        },
        "end": {
            "dateTime": "2026-12-05T09:25:00-06:00",
            "timeZone": "America/Chicago",
        },
        "recurrence": ["RRULE:FREQ=DAILY"],
        "reminders": {
            "useDefault": False,
            "overrides": [
                {"method": "popup", "minutes": 30},
                {"method": "popup", "minutes": 10},
                {"method": "popup", "minutes": 0},
                {"method": "email", "minutes": 0},
            ],
        },
    }


def test_mirror_google_schedule_creates_event_and_saves_id(monkeypatch):
    from app import medications
    from app.database import get_connection

    schedule = {
        "id": "schedule-id",
        "start_date": date(2026, 12, 5),
        "local_time": "09:00",
        "time_zone": "America/Chicago",
        "frequency": "daily",
        "interval_minutes": None,
        "repeat_days": [],
        "end_date": date(2026, 12, 31),
        "duration_minutes": 25,
        "medication_display_name": "Medication",
        "medication_dosage_text": "10 mg",
        "medication_instructions": "Take with food",
    }

    class FakeCursor:
        def __init__(self, row):
            self.row = row

        def fetchone(self):
            return self.row

    class FakeConnection:
        def __init__(self):
            self.statements = []
            self.committed = False

        def execute(self, query, parameters):
            self.statements.append((query, parameters))
            return FakeCursor(schedule)

        def commit(self):
            self.committed = True

    connection = FakeConnection()
    captured = {}

    def create_event(schedule, start_time, recurrence_rule, database_connection):
        captured["start_time"] = start_time
        captured["recurrence_rule"] = recurrence_rule
        return "google-event-id"

    monkeypatch.setattr(
        medications,
        "create_google_calendar_event",
        create_event,
    )
    app.dependency_overrides[require_sign_in] = signed_in_email
    app.dependency_overrides[get_connection] = lambda: connection
    try:
        response = TestClient(app).post(
            "/api/medications/schedules/schedule-id/google"
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 201
    assert response.json() == {
        "eventId": "google-event-id",
        "message": "Google Calendar medication reminders created.",
    }
    assert "medications.review_required = false" in connection.statements[0][0]
    assert connection.statements[1][1] == {
        "event_id": "google-event-id",
        "id": "schedule-id",
    }
    assert connection.committed
    assert captured["start_time"].isoformat() == "2026-12-05T09:00:00-06:00"
    assert captured["start_time"].tzinfo == ZoneInfo("America/Chicago")
    assert captured["recurrence_rule"] == "RRULE:FREQ=DAILY;UNTIL=20261231T235959Z"


def test_mirror_google_schedule_allows_indefinite_recurrence(monkeypatch):
    from app import medications
    from app.database import get_connection

    schedule = {
        "id": "schedule-id",
        "start_date": date(2026, 12, 5),
        "local_time": "06:00",
        "time_zone": "America/Chicago",
        "frequency": "daily",
        "interval_minutes": None,
        "repeat_days": [],
        "end_date": None,
        "duration_minutes": 25,
        "medication_display_name": "Medication",
        "medication_dosage_text": "10 mg",
        "medication_instructions": "Take with food",
    }

    class FakeCursor:
        def __init__(self, row):
            self.row = row

        def fetchone(self):
            return self.row

    class FakeConnection:
        def __init__(self):
            self.statements = []
            self.committed = False

        def execute(self, query, parameters):
            self.statements.append((query, parameters))
            return FakeCursor(schedule)

        def commit(self):
            self.committed = True

    captured = {}
    connection = FakeConnection()
    monkeypatch.setattr(
        medications,
        "create_google_calendar_event",
        lambda schedule, start_time, recurrence_rule, database_connection:
            captured.update({"recurrence_rule": recurrence_rule}) or "google-event-id",
    )
    app.dependency_overrides[require_sign_in] = signed_in_email
    app.dependency_overrides[get_connection] = lambda: connection
    try:
        response = TestClient(app).post(
            "/api/medications/schedules/schedule-id/google"
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 201
    assert response.json()["eventId"] == "google-event-id"
    assert captured["recurrence_rule"] == "RRULE:FREQ=DAILY"
    assert connection.committed
