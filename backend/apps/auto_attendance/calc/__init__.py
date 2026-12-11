"""Pure, dependency-free daily attendance calculation engine (Python port of the reference TypeScript engine)."""
from .engine import calculate_daily_attendance
from .flags import classify_flag, verdict_after_time_correction
from .grading import event_grade_label
from .local_time import day_bounds, is_valid_date, local_date_of
from .types import (
    CALCULATION_VERSION, AttendanceEventInput, CalculationInput, CalculationInputError, CalculationResult, EligibilityTimeline,
    EligibilityTransition, OfficeVersionGeometry,
)

__all__ = [
    'CALCULATION_VERSION', 'AttendanceEventInput', 'CalculationInput', 'CalculationInputError', 'CalculationResult',
    'EligibilityTimeline', 'EligibilityTransition', 'OfficeVersionGeometry', 'calculate_daily_attendance', 'classify_flag',
    'day_bounds', 'event_grade_label', 'is_valid_date', 'local_date_of', 'verdict_after_time_correction',
]
