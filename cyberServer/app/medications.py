from fastapi import APIRouter, Depends, HTTPException, Response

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
) -> dict[str, object]:
    no_store(response)
    medication_not_implemented()


# Review or deactivate one medication.
# @param medication_id - The medication UUID from the URL.
# @param response - The HTTP response receiving cache controls.
# @returns The future updated medication.
@router.patch("/{medication_id}")
def update_medication(
    medication_id: str,
    response: Response,
    _email: str = Depends(require_sign_in),
) -> dict[str, object]:
    no_store(response)
    medication_not_implemented()


# Soft-deactivate one medication.
# @param medication_id - The medication UUID from the URL.
# @param response - The HTTP response receiving cache controls.
# @returns A future bodyless 204 response.
@router.delete("/{medication_id}", status_code=204)
def delete_medication(
    medication_id: str,
    response: Response,
    _email: str = Depends(require_sign_in),
) -> None:
    no_store(response)
    medication_not_implemented()


# Create a medication schedule.
# @param response - The HTTP response receiving cache controls.
# @returns The future created schedule.
@router.post("/schedules", status_code=201)
def create_schedule(
    response: Response,
    _email: str = Depends(require_sign_in),
) -> dict[str, object]:
    no_store(response)
    medication_not_implemented()


# Edit or enable one medication schedule.
# @param schedule_id - The schedule UUID from the URL.
# @param response - The HTTP response receiving cache controls.
# @returns The future updated schedule.
@router.patch("/schedules/{schedule_id}")
def update_schedule(
    schedule_id: str,
    response: Response,
    _email: str = Depends(require_sign_in),
) -> dict[str, object]:
    no_store(response)
    medication_not_implemented()


# Disable one medication schedule.
# @param schedule_id - The schedule UUID from the URL.
# @param response - The HTTP response receiving cache controls.
# @returns A future bodyless 204 response.
@router.delete("/schedules/{schedule_id}", status_code=204)
def delete_schedule(
    schedule_id: str,
    response: Response,
    _email: str = Depends(require_sign_in),
) -> None:
    no_store(response)
    medication_not_implemented()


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
