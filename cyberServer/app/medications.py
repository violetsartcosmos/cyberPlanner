from datetime import date

from fastapi import APIRouter, Body, Depends, HTTPException, Response

import psycopg

from app.database import get_connection
from app.session import require_sign_in

router = APIRouter(prefix="/api/medications", tags=["medications"])


# Set the Node-compatible cache policy on medication skeleton responses.
# @param response - The response receiving cache controls.
# @returns No value.
def no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


# Report an operation whose Python parity implementation is still pending.
# @returns No value; always raises the documented 501 response.
def medication_not_implemented() -> None:
    raise HTTPException(
        status_code=501,
        detail="Medication parity is not implemented.",
    )


# List medications, refills, and schedules.
# @param response - The HTTP response receiving cache controls.
# @returns The future Node-compatible medication collection.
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

def find_medication(
        connection: psycopg.Connection, medication_id
        ) -> dict[str, object]:
    medication = connection.execute(
        "SELECT * FROM medications WHERE id = :id",
        {"id": medication_id}
    ).fetchone()
    if not medication:
        raise HTTPException(status_code=404, detail="Medication not found")
    return medication

# Review or deactivate one medication.
# @param medication_id - The medication UUID from the URL.
# @param response - The HTTP response receiving cache controls.
# @returns The future updated medication.
@router.patch("/{medication_id}")
def update_medication(
    medication_id: str,
    response: Response,
    _email: str = Depends(require_sign_in),
    connection: psycopg.Connection = Depends(get_connection),
    body: dict[str, object] = Body({
    "reviewed": bool,
    "displayName": str,
    "medicalName": str,
    "dosageText": str,
    "instructions": str,
    "critical": bool,
    "active": bool
  }),
) -> dict[str, object]:
    
    no_store(response)
    med = find_medication(connection, medication_id)
    update_medication = {
        "reviewed": body.get("reviewed", False),
        "displayName": body.get("displayName", med.display_name),
        "critical": body.get("critical", med.critical),
        "medicalName": body.get("medicalName", med.medical_name),
        "dosageText": body.get("dosageText", med.dosage_text),
        "instructions": body.get("instructions", med.instructions),
        "active": body.get("active", med.active)
    }
    return connection.execute(
        """
        UPDATE medications
        SET reviewed = :reviewed,
            display_name = :displayName,
            critical = :critical,
            medical_name = :medicalName,
            dosage_text = :dosageText,
            instructions = :instructions,
            active = :active
        WHERE id = :id
        RETURNING id
        """,
        {**update_medication, "id": medication_id}
    )


# Soft-deactivate one medication.
# @param medication_id - The medication UUID from the URL.
# @param response - The HTTP response receiving cache controls.
# @returns A future bodyless 204 response.
@router.delete("/{medication_id}", status_code=204)
def delete_medication(
    medication_id: str,
    response: Response,
    _email: str = Depends(require_sign_in),
    connection: psycopg.Connection = Depends(get_connection),
) -> None:
    no_store(response)
    connection.execute(
        """
        UPDATE medications
        SET active = FALSE
        WHERE id = :id
        """,
        {"id": medication_id}
    )


# Create a medication schedule.
# @param response - The HTTP response receiving cache controls.
# @returns The future created schedule.
@router.post("/schedules", status_code=201)
def create_schedule(
    response: Response,
    data: dict[str, object],
    _email: str = Depends(require_sign_in),
    connection: psycopg.Connection = Depends(get_connection),
) -> dict[str, object]:
    no_store(response)
    medication_id = data.get("medicationId")
    medication = find_medication(connection, medication_id)
    if medication is None:
        raise HTTPException(status_code=404, detail="Medication not found")
    schedule = {
        **data,
        "startDate": date.fromisoformat(str(data["startDate"])),
        "endDate": (
            date.fromisoformat(str(data["endDate"])) if data.get("endDate") else None
        ),
    }
    return connection.execute(
        """
        INSERT INTO schedules (
            medication_id, 
            name,
            frequency,
            interval_minutes,
            repeat_days,
            local_time,
            time_zone,
            start_date,
            end_date,
            severity,
            recheck_minutes,
            sound,
            enabled
        )
        VALUES (:medicationId,
                :name,
                :frequency,
                :intervalMinutes,
                :repeatDays,
                :localTime,
                :timeZone,
                :startDate,
                :endDate,
                :severity,
                :recheckMinutes,
                :sound,
                :enabled)
        RETURNING id
        """,
        schedule
    )


# Edit or enable one medication schedule.
# @param schedule_id - The schedule UUID from the URL.
# @param response - The HTTP response receiving cache controls.
# @returns The future updated schedule.
@router.patch("/schedules/{schedule_id}")
def update_schedule(
    schedule_id: str,
    response: Response,
    _email: str = Depends(require_sign_in),
    connection: psycopg.Connection = Depends(get_connection),
    body: dict[str, object] = Body({
        "name": str,
        "frequency": "daily" | "every_other_day" | "weekly" | "interval",
        "intervalMinutes": int | None,
        "repeatDays": list[int],
        "localTime": str,
        "timeZone": str,
        "severity": int,
        "recheckMinutes": int,
        "sound": str,
        "enabled": bool,
    }),
) -> dict[str, object]:
    no_store(response)
    schedule = connection.execute(
        """
        SELECT * FROM medication_schedules WHERE id = :id
        """,
        {"id": schedule_id}
    ).fetchone()
    update_medication = {
            "name": body.get("name", schedule.name),
            "frequency": body.get("frequency", schedule.frequency),
            "intervalMinutes": body.get("intervalMinutes", schedule.interval_minutes),
            "repeatDays": body.get("repeatDays", schedule.repeat_days),
            "localTime": body.get("localTime", schedule.local_time),
            "timeZone": body.get("timeZone", schedule.time_zone),
            "severity": body.get("severity", schedule.severity),
            "recheckMinutes": body.get("recheckMinutes", schedule.recheck_minutes),
            "sound": body.get("sound", schedule.sound),
            "enabled": body.get("enabled", schedule.enabled)
    }
    return connection.execute(
            """
            UPDATE medication_schedules
            SET name = :name,
                frequency = :frequency,
                interval_minutes = :intervalMinutes,
                repeat_days = :repeatDays,
                local_time = :localTime,
                time_zone = :timeZone,
                severity = :severity,
                recheck_minutes = :recheckMinutes,
                sound = :sound,
                enabled = :enabled
            WHERE id = :id
            RETURNING id
            """,
            {**update_medication, "id": schedule_id}
        )


# Disable one medication schedule.
# @param schedule_id - The schedule UUID from the URL.
# @param response - The HTTP response receiving cache controls.
# @returns A future bodyless 204 response.
@router.delete("/schedules/{schedule_id}", status_code=204)
def delete_schedule(
    schedule_id: str,
    response: Response,
    connection: psycopg.Connection = Depends(get_connection)
) -> None:
    no_store(response)
    connection.execute(
        """
        UPDATE medication_schedules SET enabled = false WHERE id = :id
        """,
        {"id": schedule_id}
    )
    


# Mirror one enabled schedule into Google Calendar.
# @param schedule_id - The schedule UUID from the URL.
# @param response - The HTTP response receiving cache controls.
# @returns The future Google event ID and message.
@router.post("/schedules/{schedule_id}/google", status_code=201)
def mirror_google_schedule(
    schedule_id: str,
    response: Response,
    _email: str = Depends(require_sign_in),
) -> dict[str, object]:
    no_store(response)
    medication_not_implemented()


# List due medication occurrences.
# @param response - The HTTP response receiving cache controls.
# @returns The future pending reminder collection.
@router.get("/reminders")
def list_reminders(
    response: Response,
    _email: str = Depends(require_sign_in),
) -> list[dict[str, object]]:
    no_store(response)
    medication_not_implemented()


# Record that one medication dose was taken.
# @param medication_id - The medication UUID from the URL.
# @param response - The HTTP response receiving cache controls.
# @returns The future persisted dose.
@router.post("/{medication_id}/doses", status_code=201)
def record_dose(
    medication_id: str,
    response: Response,
    _email: str = Depends(require_sign_in),
) -> dict[str, object]:
    no_store(response)
    medication_not_implemented()


# Snooze one unanswered occurrence.
# @param occurrence_id - The occurrence UUID from the URL.
# @param response - The HTTP response receiving cache controls.
# @returns The future updated occurrence.
@router.patch("/occurrences/{occurrence_id}")
def snooze_occurrence(
    occurrence_id: str,
    response: Response,
    _email: str = Depends(require_sign_in),
) -> dict[str, object]:
    no_store(response)
    medication_not_implemented()


# Record one browser, email, or Calendar delivery.
# @param occurrence_id - The occurrence UUID from the URL.
# @param response - The HTTP response receiving cache controls.
# @returns The future persisted delivery.
@router.post("/occurrences/{occurrence_id}/deliveries", status_code=201)
def record_delivery(
    occurrence_id: str,
    response: Response,
    _email: str = Depends(require_sign_in),
) -> dict[str, object]:
    no_store(response)
    medication_not_implemented()
