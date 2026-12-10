"""
The AI voice assistant's tool catalogue (TEAM_CONTEXT plan Phase 2A). Every tool is an EXISTING intent and executor -
no new way to read or change data is created here:

  read    - runs at once through execute_intent() (its registry permission gate included) and its own message is the
            answer. The model never writes the numbers the person hears.
  write   - never runs at once: the arguments are validated with the same parsers the spoken flow uses, then turned into
            a proposal the person must confirm (assistant_proposals.py), which runs through execute_intent() again.
  handoff - the existing multi-turn flow for that intent takes over (Punch In/Out with Face ID, approvals, another
            employee's payslip) exactly as if the rule engine had matched it. Punching never runs through the model.

Only tools whose intent the user is permitted to run are ever offered to the model (least privilege), and
execute_intent() checks the permission again at execution time.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from apps.voice_commands import executor as ex
from apps.voice_commands.matcher import get_required_permission
from apps.voice_commands.permissions import has_required_permission

KIND_READ = 'read'
KIND_WRITE = 'write'
KIND_HANDOFF = 'handoff'

_NO_ARGS = {'type': 'object', 'properties': {}, 'additionalProperties': False}
_PERIOD_ARGS = {
    'type': 'object',
    'properties': {'period': {'type': 'string', 'description': 'Optional pay period as spoken, e.g. "last month", "October 2026".'}},
    'additionalProperties': False,
}
_NAME_ARGS = {
    'type': 'object',
    'properties': {'employee_name': {'type': 'string', 'description': "The colleague's name as spoken."}},
    'additionalProperties': False,
}


@dataclass(frozen=True)
class ToolSpec:
    name: str
    intent: str
    kind: str
    description: str
    parameters: dict = field(default_factory=lambda: dict(_NO_ARGS))


TOOLS: tuple[ToolSpec, ...] = (
    # --- read: answered at once from the existing executor ---
    ToolSpec('check_leave_balance', ex.INTENT_CHECK_LEAVE_BALANCE, KIND_READ, "The caller's own remaining leave balance."),
    ToolSpec('check_leave_status', ex.INTENT_CHECK_LEAVE_STATUS, KIND_READ, "Status of the caller's own leave requests."),
    ToolSpec('check_attendance_stats', ex.INTENT_CHECK_ATTENDANCE_STATS, KIND_READ, "The caller's own attendance percentage this month."),
    ToolSpec('check_attendance_summary', ex.INTENT_CHECK_ATTENDANCE_SUMMARY, KIND_READ, "The caller's own monthly attendance summary."),
    ToolSpec('check_my_payslip', ex.INTENT_CHECK_MY_PAYSLIP, KIND_READ, "The caller's own latest payslip figures."),
    ToolSpec('check_team_leave_queue', ex.INTENT_CHECK_TEAM_LEAVE_QUEUE, KIND_READ, "Pending leave requests of the caller's team (approvers only)."),
    ToolSpec('check_team_attendance', ex.INTENT_CHECK_TEAM_ATTENDANCE, KIND_READ, "Today's team attendance (managers/HR only)."),
    ToolSpec('check_pending_payroll_cycles', ex.INTENT_CHECK_PENDING_PAYROLL_CYCLES, KIND_READ, 'Payroll cycles waiting for action (payroll staff only).'),
    ToolSpec('check_payroll_cost_summary', ex.INTENT_CHECK_PAYROLL_COST_SUMMARY, KIND_READ, 'Total payroll cost for a period (payroll staff only).', _PERIOD_ARGS),
    ToolSpec('check_branch_payroll_breakdown', ex.INTENT_CHECK_BRANCH_PAYROLL_BREAKDOWN, KIND_READ, 'Payroll cost per branch for a period (payroll staff only).', _PERIOD_ARGS),
    ToolSpec('greeting', ex.INTENT_GREETING, KIND_READ, 'Reply to a greeting or "what can you do".'),
    # --- write: proposal first, runs only after the person confirms ---
    ToolSpec(
        'apply_leave', ex.INTENT_APPLY_LEAVE, KIND_WRITE, 'Apply for leave for the caller.',
        {
            'type': 'object',
            'properties': {
                'leave_type': {'type': 'string', 'description': 'e.g. casual, sick, earned.'},
                'start_date': {'type': 'string', 'description': 'First day, YYYY-MM-DD.'},
                'end_date': {'type': 'string', 'description': 'Last day, YYYY-MM-DD (same as start_date for one day).'},
                'reason': {'type': 'string', 'description': 'Reason in the caller\'s words.'},
            },
            'required': ['leave_type', 'start_date', 'end_date', 'reason'],
            'additionalProperties': False,
        },
    ),
    ToolSpec(
        'request_attendance_correction', ex.INTENT_REQUEST_ATTENDANCE_CORRECTION, KIND_WRITE,
        "Ask for a correction of the caller's own punch on a past date.",
        {
            'type': 'object',
            'properties': {
                'date': {'type': 'string', 'description': 'YYYY-MM-DD, today or earlier.'},
                'punch_type': {'type': 'string', 'enum': ['IN', 'OUT', 'BOTH']},
                'correct_in_time': {'type': 'string', 'description': 'HH:MM (24 h), needed for IN or BOTH.'},
                'correct_out_time': {'type': 'string', 'description': 'HH:MM (24 h), needed for OUT or BOTH.'},
                'reason': {'type': 'string', 'description': 'forgot, biometric, field work, system downtime or other.'},
            },
            'required': ['date', 'punch_type', 'reason'],
            'additionalProperties': False,
        },
    ),
    ToolSpec('cancel_leave', ex.INTENT_CANCEL_LEAVE, KIND_WRITE, "Cancel the caller's own single pending leave request."),
    ToolSpec('acknowledge_payslip', ex.INTENT_ACKNOWLEDGE_PAYSLIP, KIND_WRITE, "Mark the caller's own latest payslip as acknowledged."),
    ToolSpec(
        'raise_payslip_query', ex.INTENT_RAISE_PAYSLIP_QUERY, KIND_WRITE, "Raise a question about the caller's own payslip.",
        {
            'type': 'object',
            'properties': {'description': {'type': 'string', 'description': 'The question, in the caller\'s words.'}},
            'required': ['description'],
            'additionalProperties': False,
        },
    ),
    # --- handoff: the existing guided flow takes over ---
    ToolSpec('punch_in', ex.INTENT_CLOCK_IN, KIND_HANDOFF, 'Punch In (the app then runs its own Face ID check).'),
    ToolSpec('punch_out', ex.INTENT_CLOCK_OUT, KIND_HANDOFF, 'Punch Out (the app then runs its own Face ID check).'),
    ToolSpec('approve_leave', ex.INTENT_APPROVE_LEAVE, KIND_HANDOFF, "Approve a team member's leave request.", _NAME_ARGS),
    ToolSpec('reject_leave', ex.INTENT_REJECT_LEAVE, KIND_HANDOFF, "Reject a team member's leave request.", _NAME_ARGS),
    ToolSpec('approve_attendance_correction', ex.INTENT_APPROVE_ATTENDANCE_CORRECTION, KIND_HANDOFF, "Approve a team member's attendance correction.", _NAME_ARGS),
    ToolSpec('reject_attendance_correction', ex.INTENT_REJECT_ATTENDANCE_CORRECTION, KIND_HANDOFF, "Reject a team member's attendance correction.", _NAME_ARGS),
    ToolSpec('check_employee_payslip', ex.INTENT_CHECK_EMPLOYEE_PAYSLIP, KIND_HANDOFF, "Look up another employee's payslip (payroll staff only).", _NAME_ARGS),
)

TOOLS_BY_NAME: dict[str, ToolSpec] = {tool.name: tool for tool in TOOLS}


def is_permitted(user, tool: ToolSpec, lang: str) -> bool:
    permission = get_required_permission(tool.intent, lang=lang)
    return not permission or has_required_permission(user, permission)


def tools_for_user(user, lang: str) -> list[ToolSpec]:
    """Only the tools this person may run - the model never even sees the others."""
    return [tool for tool in TOOLS if is_permitted(user, tool, lang)]


def function_schemas(tools: list[ToolSpec]) -> list[dict]:
    """OpenAI-compatible `tools` array for Sarvam's chat completions."""
    return [
        {'type': 'function', 'function': {'name': tool.name, 'description': tool.description, 'parameters': tool.parameters}}
        for tool in tools
    ]
