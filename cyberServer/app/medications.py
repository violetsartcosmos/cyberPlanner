from datetime import date, datetime, time, timedelta, timezone
from uuid import uuid4
from zoneinfo import ZoneInfo
from apscheduler.triggers.interval import IntervalTrigger
from dateutil.rrule import DAILY, MINUTELY, WEEKLY, MO, TU, WE, TH, FR, SA, SU, rrule
from fastapi import APIRouter, Body, Depends, HTTPException, Response

import psycopg

from app.database import get_connection
from app.google_calendar import create_google_calendar_event
from app.session import require_sign_in

router = APIRouter(prefix="/api/medications", tags=["medications"])

WEEKDAYS = (SU, MO, TU, WE, TH, FR, SA)
# Set the cache policy on medication responses.
# @param response - The response receiving cache controls.
# @returns No value.
def no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


# List medications, refills, and schedules.
# @param response - The HTTP response receiving cache controls.
# @returns The medication collection with refills and schedules.
@router.get("")
def list_medications(
    response: Response,
    _email: str = Depends(require_sign_in),
    connection: psycopg.Connection = Depends(get_connection),
) -> list[dict[str, object]]:
    no_store(response)
    return connection.execute("""
        SELECT
            medication.id,
            medication.source_key AS "sourceKey",
            medication.display_name AS "displayName",
            medication.medical_name AS "medicalName",
            medication.dosage_text AS "dosageText",
            medication.instructions,
            medication.source_notes AS "sourceNotes",
            medication.critical,
            medication.active,
            medication.review_required AS "reviewRequired",
            medication.created_at AS "createdAt",
            medication.updated_at AS "updatedAt",
            CASE
                WHEN refill.id IS NULL THEN NULL
                ELSE json_build_object(
                    'id', refill.id,
                    'medicationId', refill.medication_id,
                    'quantityOnHand', refill.quantity_on_hand,
                    'refillQuantity', refill.refill_quantity,
                    'unitsPerDose', refill.units_per_dose,
                    'lowStockQuantity', refill.low_stock_quantity,
                    'refillBy', refill.refill_by,
                    'refillsRemaining', refill.refills_remaining
                )
            END AS refill,
            COALESCE((
                SELECT json_agg(
                    json_build_object(
                        'id', schedule.id,
                        'medicationId', schedule.medication_id,
                        'name', schedule.name,
                        'frequency', schedule.frequency,
                        'intervalMinutes', schedule.interval_minutes,
                        'durationMinutes', schedule.duration_minutes,
                        'repeatDays', schedule.repeat_days,
                        'localTime', schedule.local_time,
                        'timeZone', schedule.time_zone,
                        'startDate', schedule.start_date,
                        'endDate', schedule.end_date,
                        'severity', schedule.severity,
                        'recheckMinutes', schedule.recheck_minutes,
                        'sound', schedule.sound,
                        'enabled', schedule.enabled,
                        'googleEventId', schedule.google_event_id,
                        'createdAt', schedule.created_at,
                        'updatedAt', schedule.updated_at
                    )
                )
                FROM medication_schedules AS schedule
                WHERE schedule.medication_id = medication.id
            ), '[]'::json) AS schedules
        FROM medications AS medication
        LEFT JOIN medication_refills AS refill
            ON refill.medication_id = medication.id
        ORDER BY medication.critical DESC, medication.display_name ASC
    """).fetchall()

# Find a medication by its identifier.
# @param connection - Database connection.
# @param medication_id - Medication identifier.
# @returns The stored medication.
def find_medication(connection: psycopg.Connection, medication_id: str) -> dict[str, object]:
    medication = connection.execute(
        "SELECT * FROM medications WHERE id = %(id)s",
        {"id": medication_id}
    ).fetchone()
    if not medication:
        raise HTTPException(status_code=404, detail="Medication not found")
    return medication

# Update one medication's review and label fields.
# @param medication_id - The medication UUID from the URL.
# @param response - The HTTP response receiving cache controls.
# @param body - Fields to update.
# @returns The updated medication.
@router.patch("/{medication_id}")
def update_medication(
    medication_id: str,
    response: Response,
    _email: str = Depends(require_sign_in),
    connection: psycopg.Connection = Depends(get_connection),
    body: dict[str, object] = Body(),
) -> dict[str, object]:
    no_store(response)
    medication = find_medication(connection, medication_id)
    updated = connection.execute(
        """
        UPDATE medications
        SET review_required = %(reviewRequired)s,
            display_name = %(displayName)s,
            critical = %(critical)s,
            medical_name = %(medicalName)s,
            dosage_text = %(dosageText)s,
            instructions = %(instructions)s,
            active = %(active)s,
            updated_at = NOW()
        WHERE id = %(id)s
        RETURNING id, source_key AS "sourceKey", display_name AS "displayName",
                  medical_name AS "medicalName", dosage_text AS "dosageText",
                  instructions, source_notes AS "sourceNotes", critical, active,
                  review_required AS "reviewRequired", created_at AS "createdAt",
                  updated_at AS "updatedAt"
        """,
        {
            "id": medication_id,
            "reviewRequired": False if body.get("reviewed") is True else medication["review_required"],
            "displayName": body.get("displayName", medication["display_name"]),
            "critical": body.get("critical", medication["critical"]),
            "medicalName": body.get("medicalName", medication["medical_name"]),
            "dosageText": body.get("dosageText", medication["dosage_text"]),
            "instructions": body.get("instructions", medication["instructions"]),
            "active": body.get("active", medication["active"]),
        },
    ).fetchone()
    connection.commit()
    return updated


# Soft-deactivate one medication.
# @param medication_id - The medication UUID from the URL.
# @param response - The HTTP response receiving cache controls.
# @returns A bodyless 204 response.
@router.delete("/{medication_id}", status_code=204)
def delete_medication(
    medication_id: str,
    response: Response,
    _email: str = Depends(require_sign_in),
    connection: psycopg.Connection = Depends(get_connection),
) -> None:
    no_store(response)
    find_medication(connection, medication_id)
    connection.execute(
        """
        UPDATE medications
        SET active = FALSE, updated_at = NOW()
        WHERE id = %(id)s
        """,
        {"id": medication_id},
    )
    connection.commit()


# Create a medication schedule with a finite or indefinite recurrence and duration.
# @param response - The HTTP response receiving cache controls.
# @param data - The medication schedule fields from the request.
# @returns The created schedule.
@router.post("/schedules", status_code=201)
def create_schedule(
    response: Response,
    data: dict[str, object],
    _email: str = Depends(require_sign_in),
    connection: psycopg.Connection = Depends(get_connection),
) -> dict[str, object]:
    no_store(response)
    if "endDate" not in data or data["endDate"] == "":
        raise HTTPException(
            status_code=400,
            detail="Choose an end date or select repeat indefinitely.",
        )
    duration_minutes = data.get("durationMinutes")
    if not isinstance(duration_minutes, int) or isinstance(duration_minutes, bool) or duration_minutes < 1:
        raise HTTPException(
            status_code=400,
            detail="Medication event duration must be a positive whole number of minutes.",
        )
    start_date = date.fromisoformat(str(data["startDate"]))
    end_date = (
        date.fromisoformat(str(data["endDate"])) if data["endDate"] is not None else None
    )
    if end_date is not None and end_date < start_date:
        raise HTTPException(
            status_code=400,
            detail="The end date must be on or after the start date.",
        )
    medication = find_medication(connection, data["medicationId"])
    if data["enabled"] and medication["review_required"]:
        raise HTTPException(status_code=400, detail="Review this medication before enabling its alarm.")
    schedule = {
        **data,
        "id": uuid4(),
        "startDate": start_date,
        "endDate": end_date,
    }
    created_schedule = connection.execute(
        """
        INSERT INTO medication_schedules (
            id,
            medication_id, 
            name,
            frequency,
            interval_minutes,
            duration_minutes,
            repeat_days,
            local_time,
            time_zone,
            start_date,
            end_date,
            severity,
            recheck_minutes,
            sound,
            enabled,
            updated_at
        )
        VALUES (%(id)s,
                %(medicationId)s,
                %(name)s,
                %(frequency)s,
                %(intervalMinutes)s,
                %(durationMinutes)s,
                %(repeatDays)s,
                %(localTime)s,
                %(timeZone)s,
                %(startDate)s,
                %(endDate)s,
                %(severity)s,
                %(recheckMinutes)s,
                %(sound)s,
                %(enabled)s,
                NOW())
        RETURNING
            id,
            medication_id AS "medicationId",
            name,
            frequency,
            interval_minutes AS "intervalMinutes",
            duration_minutes AS "durationMinutes",
            repeat_days AS "repeatDays",
            local_time AS "localTime",
            time_zone AS "timeZone",
            start_date AS "startDate",
            end_date AS "endDate",
            severity,
            recheck_minutes AS "recheckMinutes",
            sound,
            enabled,
            google_event_id AS "googleEventId",
            created_at AS "createdAt",
            updated_at AS "updatedAt"
        """,
        schedule
    ).fetchone()
    connection.commit()
    return created_schedule


# Edit or enable one medication schedule.
# @param schedule_id - The schedule UUID from the URL.
# @param response - The HTTP response receiving cache controls.
# @param body - Fields to update.
# @returns The updated schedule.
@router.patch("/schedules/{schedule_id}")
def update_schedule(
    schedule_id: str,
    response: Response,
    _email: str = Depends(require_sign_in),
    connection: psycopg.Connection = Depends(get_connection),
    body: dict[str, object] = Body(),
) -> dict[str, object]:
    no_store(response)
    schedule = connection.execute(
        """
        SELECT * FROM medication_schedules WHERE id = %(id)s
        """,
        {"id": schedule_id}
    ).fetchone()
    if not schedule:
        raise HTTPException(status_code=404, detail="That medication alarm no longer exists.")
    values = {
        "id": schedule_id,
        "name": body.get("name", schedule["name"]),
        "frequency": body.get("frequency", schedule["frequency"]),
        "intervalMinutes": body.get("intervalMinutes", schedule["interval_minutes"]),
        "repeatDays": body.get("repeatDays", schedule["repeat_days"]),
        "localTime": body.get("localTime", schedule["local_time"]),
        "timeZone": body.get("timeZone", schedule["time_zone"]),
        "severity": body.get("severity", schedule["severity"]),
        "recheckMinutes": body.get("recheckMinutes", schedule["recheck_minutes"]),
        "sound": body.get("sound", schedule["sound"]),
        "enabled": body.get("enabled", schedule["enabled"]),
    }
    updated = connection.execute(
        """
            UPDATE medication_schedules
            SET name = %(name)s,
                frequency = %(frequency)s,
                interval_minutes = %(intervalMinutes)s,
                repeat_days = %(repeatDays)s,
                local_time = %(localTime)s,
                time_zone = %(timeZone)s,
                severity = %(severity)s,
                recheck_minutes = %(recheckMinutes)s,
                sound = %(sound)s,
                enabled = %(enabled)s,
                updated_at = NOW()
            WHERE id = %(id)s
            RETURNING id, medication_id AS "medicationId", name, frequency,
                      interval_minutes AS "intervalMinutes", duration_minutes AS "durationMinutes",
                      repeat_days AS "repeatDays", local_time AS "localTime", time_zone AS "timeZone",
                      start_date AS "startDate", end_date AS "endDate", severity,
                      recheck_minutes AS "recheckMinutes", sound, enabled,
                      google_event_id AS "googleEventId", created_at AS "createdAt",
                      updated_at AS "updatedAt"
        """,
        values,
    ).fetchone()
    connection.commit()
    return updated


# Disable one medication schedule.
# @param schedule_id - The schedule UUID from the URL.
# @param response - The HTTP response receiving cache controls.
# @returns A bodyless 204 response.
@router.delete("/schedules/{schedule_id}", status_code=204)
def delete_schedule(
    schedule_id: str,
    response: Response,
    _email: str = Depends(require_sign_in),
    connection: psycopg.Connection = Depends(get_connection),
) -> None:
    no_store(response)
    updated = connection.execute(
        """
        UPDATE medication_schedules SET enabled = false, updated_at = NOW()
        WHERE id = %(id)s RETURNING id
        """,
        {"id": schedule_id},
    ).fetchone()
    if not updated:
        raise HTTPException(status_code=404, detail="That medication alarm no longer exists.")
    connection.commit()


# Build the Google Calendar recurrence rule for a medication schedule.
# @param schedule - The frequency, interval, weekdays, and optional end date.
# @returns The Google Calendar RRULE value.
def medication_recurrence_rule(schedule) -> str:
    match schedule["frequency"]:
        case "interval":
            recurrence = f"RRULE:FREQ=MINUTELY;INTERVAL={schedule['interval_minutes']}"
        case "every_other_day":
            recurrence = "RRULE:FREQ=DAILY;INTERVAL=2"
        case "weekly":
            weekday_codes = ["SU", "MO", "TU", "WE", "TH", "FR", "SA"]
            days = ",".join(weekday_codes[weekday] for weekday in schedule["repeat_days"])
            recurrence = f"RRULE:FREQ=WEEKLY;BYDAY={days}"
        case _:
            recurrence = "RRULE:FREQ=DAILY"

    if schedule["end_date"]:
        # Match the Node rule's inclusive end-of-day cutoff in UTC.
        recurrence += f";UNTIL={schedule['end_date'].isoformat().replace('-', '')}T235959Z"
    return recurrence

# Mirror one enabled schedule into Google Calendar.
# @param schedule_id - The schedule UUID from the URL.
# @param response - The HTTP response receiving cache controls.
# @returns The created Google event ID and confirmation message.
@router.post("/schedules/{schedule_id}/google", status_code=201)
def mirror_google_schedule(
    schedule_id: str,
    response: Response,
    _email: str = Depends(require_sign_in),
    connection: psycopg.Connection = Depends(get_connection)
) -> dict[str, object]:
    no_store(response)
    schedule = connection.execute(
        """
        SELECT medication_schedules.*,
               medications.display_name AS medication_display_name,
               medications.dosage_text AS medication_dosage_text,
               medications.instructions AS medication_instructions
        FROM medication_schedules
        JOIN medications ON medication_schedules.medication_id = medications.id
        WHERE medication_schedules.id = %(id)s
        AND medication_schedules.enabled = true
        AND medications.review_required = false
        """,
        {"id": schedule_id},
    ).fetchone()
    if not schedule:
        raise HTTPException(status_code=404, detail="Schedule not found")
    start_time = datetime.combine(
        schedule["start_date"], time.fromisoformat(schedule["local_time"])
    ).replace(tzinfo=ZoneInfo(schedule["time_zone"])).astimezone(timezone.utc)
    recurrence_rule = medication_recurrence_rule(schedule)
    event_id = create_google_calendar_event(
        schedule, start_time, recurrence_rule, connection
    )
    connection.execute(
        """
        UPDATE medication_schedules
        SET google_event_id = %(event_id)s, updated_at = NOW()
        WHERE id = %(id)s
        """,
        {"event_id": event_id, "id": schedule_id},
    )
    connection.commit()
    return {
        "eventId": event_id,
        "message": "Google Calendar medication reminders created.",
    }

# Generate occurrences for active schedules within the requested time window.
# @param connection - Database connection.
# @param from_time - Earliest reminder time to include.
# @param until_time - Latest reminder time to include.
# @returns No value.
def create_medication_reminders(
    connection: psycopg.Connection, from_time: datetime, until_time: datetime
) -> None:
    schedules = connection.execute(
        """
        SELECT medication_schedules.*
        FROM medication_schedules
        JOIN medications ON medication_schedules.medication_id = medications.id
        WHERE medication_schedules.enabled = true
          AND medications.active = true
          AND medications.review_required = false
        """
    ).fetchall()
    for schedule in schedules:
        schedule_start = datetime.combine(
            schedule["start_date"], time.fromisoformat(schedule["local_time"]),
            tzinfo=ZoneInfo(schedule["time_zone"]),
        )
        end = datetime.combine(
            schedule["end_date"], time.fromisoformat(schedule["local_time"]),
            tzinfo=ZoneInfo(schedule["time_zone"]),
        ).astimezone(timezone.utc) if schedule["end_date"] else None
        if schedule["frequency"] == "interval":
            # A 30-minute schedule starting at 6:10 repeats at 6:40, 7:10, and so on.
            # Find the first scheduled time on or after the window starts.
            recurrence = rrule(
                MINUTELY,
                dtstart=IntervalTrigger(
                    minutes=schedule["interval_minutes"],
                    start_date=schedule_start.astimezone(timezone.utc),
                ).get_next_fire_time(None, from_time),
                until=end,
                interval=schedule["interval_minutes"],
            )
        else:
            # Daily repeats every day; every-other-day counts from the schedule's start day.
            # Weekly uses the selected weekdays. All three keep the saved local time.
            recurrence = rrule(
                WEEKLY if schedule["frequency"] == "weekly" else DAILY,
                dtstart=schedule_start, until=end,
                interval=2 if schedule["frequency"] == "every_other_day" else 1,
                byweekday=[WEEKDAYS[weekday] for weekday in schedule["repeat_days"]]
                if schedule["frequency"] == "weekly" else None,
            )

        # Save reminders in the requested window; the database skips any already saved.
        for occurrence in recurrence.between(from_time, until_time, inc=True):
            connection.execute(
                """
                INSERT INTO medication_occurrences
                    (id, medication_id, schedule_id, scheduled_at, severity, next_check_at)
                VALUES (%(id)s, %(medication_id)s, %(schedule_id)s,
                        %(scheduled_at)s, %(severity)s, %(scheduled_at)s)
                ON CONFLICT (schedule_id, scheduled_at) DO NOTHING
                """,
                {
                    "id": uuid4(),
                    "medication_id": schedule["medication_id"],
                    "schedule_id": schedule["id"],
                    "scheduled_at": occurrence,
                    "severity": schedule["severity"],
                },
            )
    connection.commit()

# List due medication occurrences.
# @param response - The HTTP response receiving cache controls.
# @returns Pending reminders with their medication and schedule information.
@router.get("/reminders")
def list_reminders(
    response: Response,
    _email: str = Depends(require_sign_in),
    connection: psycopg.Connection = Depends(get_connection),
) -> list[dict[str, object]]:
    no_store(response)
    now = datetime.now(timezone.utc)
    create_medication_reminders(connection, now - timedelta(days=1), now + timedelta(days=2))
    return connection.execute(
        """
        SELECT occurrence.id, occurrence.medication_id AS "medicationId",
               occurrence.schedule_id AS "scheduleId", occurrence.scheduled_at AS "scheduledAt",
               CASE
                   WHEN %(now)s - occurrence.scheduled_at >= INTERVAL '60 minutes' THEN 3
                   WHEN %(now)s - occurrence.scheduled_at >= schedule.recheck_minutes * INTERVAL '1 minute'
                        AND schedule.severity < 2 THEN 2
                   ELSE schedule.severity
               END AS severity,
               occurrence.next_check_at AS "nextCheckAt",
               occurrence.last_notified_at AS "lastNotifiedAt",
               occurrence.snoozed_until AS "snoozedUntil",
               occurrence.acknowledged_at AS "acknowledgedAt", occurrence.created_at AS "createdAt",
               json_build_object(
                   'displayName', medication.display_name,
                   'dosageText', medication.dosage_text,
                   'critical', medication.critical
               ) AS medication,
               json_build_object(
                   'recheckMinutes', schedule.recheck_minutes,
                   'severity', schedule.severity,
                   'sound', schedule.sound
               ) AS schedule
        FROM medication_occurrences AS occurrence
        JOIN medications AS medication ON medication.id = occurrence.medication_id
        JOIN medication_schedules AS schedule ON schedule.id = occurrence.schedule_id
        WHERE occurrence.acknowledged_at IS NULL
          AND occurrence.scheduled_at <= %(now)s
          AND (occurrence.snoozed_until IS NULL OR occurrence.snoozed_until <= %(now)s)
          AND medication.active = true AND schedule.enabled = true
        ORDER BY severity DESC, occurrence.scheduled_at ASC
        """,
        {"now": now},
    ).fetchall()


# Record a dose, acknowledge its reminder, and update refill stock.
# @param medication_id - The medication UUID from the URL.
# @param response - The HTTP response receiving cache controls.
# @param body - Optional occurrence and quantity.
# @returns The recorded dose.
@router.post("/{medication_id}/doses", status_code=201)
def record_dose(
    medication_id: str,
    response: Response,
    body: dict[str, object],
    _email: str = Depends(require_sign_in),
    connection: psycopg.Connection = Depends(get_connection),
) -> dict[str, object]:
    no_store(response)
    with connection.transaction():
        medication = connection.execute(
            "SELECT id FROM medications WHERE id = %(id)s FOR UPDATE",
            {"id": medication_id},
        ).fetchone()
        if not medication:
            raise HTTPException(status_code=404, detail="That medication no longer exists.")
        if body.get("occurrenceId"):
            occurrence = connection.execute(
                """
                SELECT medication_id FROM medication_occurrences
                WHERE id = %(id)s FOR UPDATE
                """,
                {"id": body["occurrenceId"]},
            ).fetchone()
            if not occurrence or str(occurrence["medication_id"]) != medication_id:
                raise HTTPException(status_code=404, detail="That medication reminder no longer exists.")
            if connection.execute(
                "SELECT id FROM medication_doses WHERE occurrence_id = %(id)s",
                {"id": body["occurrenceId"]},
            ).fetchone():
                raise HTTPException(status_code=409, detail="That medication dose is already recorded.")
        refill = connection.execute(
            "SELECT * FROM medication_refills WHERE medication_id = %(id)s FOR UPDATE",
            {"id": medication_id},
        ).fetchone()
        quantity = body.get("quantity")
        if quantity is None:
            quantity = refill["units_per_dose"] if refill else 1
        dose = connection.execute(
            """
            INSERT INTO medication_doses (id, medication_id, occurrence_id, quantity)
            VALUES (%(id)s, %(medicationId)s, %(occurrenceId)s, %(quantity)s)
            RETURNING id, medication_id AS "medicationId", occurrence_id AS "occurrenceId",
                      taken_at AS "takenAt", quantity, note
            """,
            {
                "id": uuid4(),
                "medicationId": medication_id,
                "occurrenceId": body.get("occurrenceId"),
                "quantity": quantity,
            },
        ).fetchone()
        if refill:
            connection.execute(
                """
                UPDATE medication_refills
                SET quantity_on_hand = GREATEST(quantity_on_hand - %(quantity)s, 0)
                WHERE medication_id = %(id)s
                """,
                {"id": medication_id, "quantity": quantity},
            )
        if body.get("occurrenceId"):
            connection.execute(
                """
                UPDATE medication_occurrences SET acknowledged_at = %(takenAt)s, snoozed_until = NULL
                WHERE id = %(id)s
                """,
                {"id": body["occurrenceId"], "takenAt": dose["takenAt"]},
            )
    connection.commit()
    return dose


# Snooze one unanswered occurrence.
# @param occurrence_id - The occurrence UUID from the URL.
# @param response - The HTTP response receiving cache controls.
# @param body - Number of minutes to snooze.
# @returns The updated occurrence.
@router.patch("/occurrences/{occurrence_id}")
def snooze_occurrence(
    occurrence_id: str,
    response: Response,
    body: dict[str, int],
    _email: str = Depends(require_sign_in),
    connection: psycopg.Connection = Depends(get_connection),
) -> dict[str, object]:
    no_store(response)
    snoozed_until = datetime.now(timezone.utc) + timedelta(minutes=body["snoozeMinutes"])
    occurrence = connection.execute(
        """
        UPDATE medication_occurrences
        SET snoozed_until = %(until)s, next_check_at = %(until)s
        WHERE id = %(id)s AND acknowledged_at IS NULL
        RETURNING id, medication_id AS "medicationId", schedule_id AS "scheduleId",
                  scheduled_at AS "scheduledAt", severity, next_check_at AS "nextCheckAt",
                  last_notified_at AS "lastNotifiedAt", snoozed_until AS "snoozedUntil",
                  acknowledged_at AS "acknowledgedAt", created_at AS "createdAt"
        """,
        {"id": occurrence_id, "until": snoozed_until},
    ).fetchone()
    if not occurrence:
        raise HTTPException(status_code=409, detail="That medication reminder is no longer active.")
    connection.commit()
    return occurrence


# Record one browser, email, or Calendar delivery.
# @param occurrence_id - The occurrence UUID from the URL.
# @param response - The HTTP response receiving cache controls.
# @param body - Delivery channel and severity.
# @returns The persisted delivery.
@router.post("/occurrences/{occurrence_id}/deliveries", status_code=201)
def record_delivery(
    occurrence_id: str,
    response: Response,
    body: dict[str, object],
    _email: str = Depends(require_sign_in),
    connection: psycopg.Connection = Depends(get_connection),
) -> dict[str, object]:
    no_store(response)
    delivery = connection.execute(
        """
        INSERT INTO medication_deliveries (id, occurrence_id, channel, severity)
        VALUES (%(id)s, %(occurrenceId)s, %(channel)s, %(severity)s)
        ON CONFLICT (occurrence_id, channel, severity)
        DO UPDATE SET occurrence_id = medication_deliveries.occurrence_id
        RETURNING id, occurrence_id AS "occurrenceId", channel, severity,
                  delivered_at AS "deliveredAt", external_id AS "externalId"
        """,
        {"id": uuid4(), "occurrenceId": occurrence_id, **body},
    ).fetchone()
    connection.commit()
    return delivery
