"""Celery tasks for Smart Geo Attendance."""
from celery import shared_task


@shared_task
def drain_aggregation_work():
    """Process due aggregation work. Also nudged after every committed event; the reconcile task is the safety net."""
    from apps.auto_attendance.services.aggregation import drain

    return drain()


@shared_task
def reconcile_aggregation():
    """Periodic recovery: re-queues days that may be stale and drains the queue (covers lost messages and crashed workers)."""
    from apps.auto_attendance.services.aggregation import reconcile

    return reconcile()


@shared_task(bind=True, max_retries=5)
def sync_branch_geofence(self, branch_id):
    """Retry of a geofence sync that failed right after HR saved a branch. Backs off; the reconcile sweep is the net."""
    from apps.auto_attendance.services.geofence import sync_branch

    try:
        return sync_branch(branch_id)
    except Exception as exc:  # noqa: BLE001
        raise self.retry(exc=exc, countdown=min(60 * 2 ** self.request.retries, 900))


@shared_task
def escalate_pending_verifications():
    """Notify approvers once per employee-day about an unverified arrival (no-op while the feature is disabled)."""
    from apps.auto_attendance.services.reminders import escalate_pending_verifications as run

    return run()


@shared_task
def run_live_bridge():
    """LIVE mode: write official IN/OUT punches for live employees and flag drift. A no-op while the LIVE switch is off."""
    from apps.auto_attendance.services.live_close import run_pass

    return run_pass()


@shared_task
def send_push_reminders():
    """Backup push for an unfinished daily face verification. A no-op until the push rule is on and Firebase is configured."""
    from apps.auto_attendance.services.push_reminders import run

    return run()


@shared_task
def purge_location_evidence():
    """Nightly retention pass: erases old exact coordinates and old rejected-event records. A no-op until retention rules are set."""
    from apps.auto_attendance.services.retention import run

    return run()
