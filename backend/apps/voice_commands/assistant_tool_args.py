"""
Validation of the arguments the model proposes for a WRITE tool (TEAM_CONTEXT plan Phase 2B). The model is untrusted
input: every value goes through the SAME parsers the spoken step-by-step flow uses (slot_extractor /
correction_slot_extractor), unknown or extra keys are refused, sizes are capped, and anything missing produces the
same question the spoken flow would ask. The result is plain JSON (ISO dates, HH:MM times) so it can be stored with
the proposal; to_execution_slots() turns it back into what execute_intent() expects.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta

from apps.hrms.models import LEAVE_TYPE_CHOICES
from apps.voice_commands import correction_slot_extractor as correction
from apps.voice_commands import slot_extractor as leave
from apps.voice_commands.language import text

MAX_TEXT_CHARS = 500
MAX_LEAVE_DAYS = 60
_LEAVE_LABELS = dict(LEAVE_TYPE_CHOICES)

_TOO_LONG = {'en': 'That is too long - please keep it under 500 characters.', 'hi': 'यह बहुत लंबा है - कृपया 500 अक्षरों से कम रखें।'}
_BAD_RANGE = {
    'en': 'The leave end date must be on or after the start date, and within 60 days of it.',
    'hi': 'छुट्टी की आख़िरी तारीख़ शुरू की तारीख़ के बाद (60 दिनों के अंदर) होनी चाहिए।',
}
_UNEXPECTED = {'en': "I couldn't use those details - please say it again.", 'hi': 'मैं उन जानकारियों का उपयोग नहीं कर सका - कृपया फिर से कहें।'}


class ToolArgumentError(Exception):
    """`message` is safe to show and speak to the person (it is one of our own questions/messages)."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


def _string(args: dict, key: str) -> str:
    value = args.get(key)
    if value is None:
        return ''
    if not isinstance(value, (str, int, float)) or isinstance(value, bool):
        raise ToolArgumentError(text(_UNEXPECTED))
    value = str(value).strip()
    if len(value) > MAX_TEXT_CHARS:
        raise ToolArgumentError(text(_TOO_LONG))
    return value


def _check_keys(args: dict, allowed: set[str]) -> None:
    if not isinstance(args, dict) or set(args) - allowed:
        raise ToolArgumentError(text(_UNEXPECTED))


def _iso_or_spoken_date(value: str, parse) -> date | None:
    try:
        return date.fromisoformat(value)
    except ValueError:
        parsed, _error = parse(value)
        return parsed if isinstance(parsed, date) else None


def _leave_slot(slot: str, raw: str, ask) -> object:
    if not raw:
        raise ToolArgumentError(ask(slot))
    if slot in ('start_date', 'end_date'):
        parsed = _iso_or_spoken_date(raw, lambda v: leave.parse_slot_answer(slot, v))
        if parsed is None:
            raise ToolArgumentError(leave.parse_slot_answer(slot, '')[1] or ask(slot))
        return parsed
    value, error = leave.parse_slot_answer(slot, raw)
    if error:
        raise ToolArgumentError(error)
    return value


def validate_apply_leave(args: dict) -> dict:
    _check_keys(args, {'leave_type', 'start_date', 'end_date', 'reason'})
    slots = {slot: _leave_slot(slot, _string(args, slot), leave.question_for_slot) for slot in leave.REQUIRED_SLOTS}
    start, end = slots['start_date'], slots['end_date']
    if end < start or (end - start) > timedelta(days=MAX_LEAVE_DAYS):
        raise ToolArgumentError(text(_BAD_RANGE))
    return {'leave_type': slots['leave_type'], 'start_date': start.isoformat(), 'end_date': end.isoformat(), 'reason': slots['reason']}


def _correction_value(slot: str, raw: str) -> object:
    if slot == 'date':
        parsed = None
        try:
            parsed = date.fromisoformat(raw)
        except ValueError:
            pass
        if parsed is not None:
            raw = parsed.strftime('%d %B %Y')  # through the spoken parser so the "no future dates" rule applies
    if slot in ('correct_in_time', 'correct_out_time') and len(raw) == 5 and raw[2] == ':':
        try:
            return datetime.strptime(raw, '%H:%M').time()
        except ValueError:
            pass
    value, error = correction.parse_slot_answer(slot, raw)
    if error:
        raise ToolArgumentError(error)
    return value


def validate_attendance_correction(args: dict) -> dict:
    allowed = {'date', 'punch_type', 'correct_in_time', 'correct_out_time', 'reason'}
    _check_keys(args, allowed)
    slots: dict = {}
    for slot in ('date', 'punch_type', 'correct_in_time', 'correct_out_time', 'reason'):
        raw = _string(args, slot)
        if raw:
            slots[slot] = _correction_value(slot, raw)
    missing = correction.next_missing_slot(slots)
    if missing:
        raise ToolArgumentError(correction.question_for_slot(missing))
    result = {'date': slots['date'].isoformat(), 'punch_type': slots['punch_type'], 'reason': slots['reason']}
    for slot in ('correct_in_time', 'correct_out_time'):
        needed = (slot == 'correct_in_time' and result['punch_type'] in ('IN', 'BOTH')) or (
            slot == 'correct_out_time' and result['punch_type'] in ('OUT', 'BOTH'))
        if needed:
            result[slot] = slots[slot].strftime('%H:%M')
    return result


def validate_payslip_query(args: dict) -> dict:
    _check_keys(args, {'description'})
    description = _string(args, 'description')
    if len(description) < 5:
        raise ToolArgumentError(text({'en': 'What is your question about the payslip?', 'hi': 'पेस्लिप के बारे में आपका सवाल क्या है?'}))
    return {'description': description}


def validate_no_args(args: dict) -> dict:
    _check_keys(args, set())
    return {}


VALIDATORS = {
    'apply_leave': validate_apply_leave,
    'request_attendance_correction': validate_attendance_correction,
    'raise_payslip_query': validate_payslip_query,
    'cancel_leave': validate_no_args,
    'acknowledge_payslip': validate_no_args,
}


def to_execution_slots(tool_name: str, stored: dict) -> dict:
    """Stored (JSON) proposal arguments -> the slot types execute_intent() expects (the same as the spoken flow)."""
    if tool_name == 'apply_leave':
        return {**stored, 'start_date': date.fromisoformat(stored['start_date']), 'end_date': date.fromisoformat(stored['end_date'])}
    if tool_name == 'request_attendance_correction':
        slots = {**stored, 'date': date.fromisoformat(stored['date'])}
        for slot in ('correct_in_time', 'correct_out_time'):
            if stored.get(slot):
                slots[slot] = time.fromisoformat(stored[slot])
        return slots
    return dict(stored)


_SUMMARY = {
    'apply_leave': {'en': 'Apply {leave_label} from {start_date} to {end_date} (reason: "{reason}")?',
                    'hi': '{start_date} से {end_date} तक {leave_label} के लिए आवेदन करें (कारण: "{reason}")?'},
    'request_attendance_correction': {'en': 'Request a {punch_type} punch correction for {date}{times} (reason: {reason})?',
                                      'hi': '{date} के {punch_type} पंच का सुधार माँगें{times} (कारण: {reason})?'},
    'cancel_leave': {'en': 'Cancel your pending leave request?', 'hi': 'आपका लंबित छुट्टी अनुरोध रद्द करें?'},
    'acknowledge_payslip': {'en': 'Mark your latest payslip as acknowledged?', 'hi': 'अपनी नवीनतम पेस्लिप को स्वीकार किया हुआ चिह्नित करें?'},
    'raise_payslip_query': {'en': 'Raise this payslip question: "{description}"?', 'hi': 'यह पेस्लिप सवाल भेजें: "{description}"?'},
}


def proposal_summary(tool_name: str, stored: dict) -> str:
    """The confirmation question, built only from validated values (never from model prose)."""
    values = dict(stored)
    values['leave_label'] = _LEAVE_LABELS.get(stored.get('leave_type'), stored.get('leave_type', ''))
    times = [stored[key] for key in ('correct_in_time', 'correct_out_time') if stored.get(key)]
    values['times'] = f" ({' - '.join(times)})" if times else ''
    return text(_SUMMARY[tool_name]).format(**{key: values.get(key, '') for key in (
        'leave_label', 'start_date', 'end_date', 'reason', 'punch_type', 'date', 'times', 'description')})
