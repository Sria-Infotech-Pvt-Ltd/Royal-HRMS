"""Geofence evidence check against the geometry in force when the event was detected. Flags only; never rejects."""
from apps.auto_attendance.services.ingest_policy import INITIAL_INSIDE_TOLERANCE_M, LOW_ACCURACY_M, distance_meters, slack_meters


def check_location(event, geometry) -> tuple[str, list[str]]:
    """Returns (location_check, flags). `geometry` is (latitude, longitude, radius_meters) or None."""
    if event.latitude is None or event.longitude is None:
        return 'NOT_AVAILABLE', []
    if geometry is None:
        return 'NOT_CHECKED', []
    accuracy = event.accuracy_meters or 0.0
    if event.accuracy_meters is not None and event.accuracy_meters > LOW_ACCURACY_M:
        return 'UNRELIABLE', ['LOW_ACCURACY']
    latitude, longitude, radius = geometry
    distance = distance_meters(event.latitude, event.longitude, float(latitude), float(longitude))
    slack = slack_meters(radius)
    if event.event_type == 'CHECK_IN':
        margin = slack if event.classification == 'BOUNDARY_TRANSITION' else INITIAL_INSIDE_TOLERANCE_M
        inconsistent = distance - accuracy > radius + margin
    else:
        inconsistent = distance + accuracy < radius - slack
    return ('INCONSISTENT', ['LOCATION_INCONSISTENT']) if inconsistent else ('CONSISTENT', [])
