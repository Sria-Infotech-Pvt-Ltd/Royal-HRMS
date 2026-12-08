"""Request and response shapes for the payroll committee (L1) approval screens."""
from rest_framework import serializers

from apps.payroll import services_committee as committee
from apps.payroll.models import PayrollCommitteeDecision

DECISION_APPROVE = 'approve'
DECISION_SEND_BACK = 'send_back'
NOTE_MAX_LENGTH = 2000


class CommitteeDecisionInputSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=[DECISION_APPROVE, DECISION_SEND_BACK])
    note = serializers.CharField(max_length=NOTE_MAX_LENGTH, required=False, allow_blank=True, default='')


class CommitteeDecisionSerializer(serializers.ModelSerializer):
    member_name = serializers.CharField(source='member.full_name', read_only=True)

    class Meta:
        model = PayrollCommitteeDecision
        fields = ['id', 'member_name', 'is_approved', 'note', 'payslip_count', 'net_pay_total', 'is_current', 'created_at']
        read_only_fields = fields


def _cycle_header(cycle) -> dict:
    return {
        'cycle_id': str(cycle.id),
        'cycle_start': cycle.cycle_start,
        'cycle_end': cycle.cycle_end,
        'pay_date': cycle.pay_date,
        'branch_name': cycle.branch.branch_name if cycle.branch else None,
        'status': cycle.status,
    }


def _progress(user, cycle, settings_obj) -> dict:
    decisions = list(committee.current_decisions(cycle))
    block = committee.decision_block_reason(user, cycle, settings_obj)
    return {
        'is_enabled': committee.is_enabled(settings_obj),
        'required_approvals': committee.required_approvals(settings_obj),
        'approved_count': sum(1 for decision in decisions if decision.is_approved),
        'is_approved': cycle.committee_l1_approved_at is not None,
        'approved_at': cycle.committee_l1_approved_at,
        'is_sent_back': any(not decision.is_approved for decision in decisions),
        'can_decide': block is None,
        'decide_block_reason': block,
    }


def committee_status(user, cycle) -> dict:
    """Everything the review panel shows for one cycle, from `user`'s point of view (can_decide is theirs)."""
    settings_obj = committee.payroll_settings()
    current = committee.current_decisions(cycle)
    return {
        **_cycle_header(cycle),
        **_progress(user, cycle, settings_obj),
        'decisions': CommitteeDecisionSerializer(current, many=True).data,
        'superseded_count': cycle.committee_decisions.filter(is_current=False).count(),
        'processed_by_name': cycle.processed_by.full_name if cycle.processed_by else None,
        'processed_at': cycle.processed_at,
        'totals': committee.cycle_totals(cycle),
        'previous': committee.previous_cycle_totals(cycle),
        'departments': committee.department_totals(cycle),
    }


def queue_row(user, cycle) -> dict:
    """One row of a committee member's list of payrolls to review."""
    settings_obj = committee.payroll_settings()
    totals = committee.cycle_totals(cycle)
    return {
        **_cycle_header(cycle),
        **_progress(user, cycle, settings_obj),
        'payslip_count': totals['payslip_count'],
        'net_total': totals['net'],
    }
