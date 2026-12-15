from ..managers import resolve_manager
from ..models import CYCLE_ACTIVE, ReviewCycle


def _active_cycle():
    return ReviewCycle.objects.filter(status=CYCLE_ACTIVE).order_by('-period_start').first()


_resolve_manager = resolve_manager     # the views' historical name for it
