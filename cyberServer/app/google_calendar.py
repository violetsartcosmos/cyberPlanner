from fastapi import APIRouter, HTTPException, Query

router = APIRouter(prefix="/api/calendar", tags=["calendar"])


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
