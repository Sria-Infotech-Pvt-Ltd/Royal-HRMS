"""Keep appraisals that started before the workflow upgrade behaving as they did.

- Cycles that already exist were run without a management-approval step: requires_final_approval is switched off for them
  (new cycles default to on).
- A review HR had already calibrated was, under the old flow, ready to publish: it is marked approved at the same moment.
- Every review's stage is recomputed with the extended stage list (an acknowledged review in an open cycle is now
  "Acknowledged"; it becomes "Completed" when the cycle closes).
- The standard 1-5 rating scale and the "Standard Review" template are created if missing (get_or_create), so a cycle
  without a chosen template has one to fall back on.
"""
from django.db import migrations

_STANDARD_POINTS = [
    {'value': 1, 'label': 'Needs Improvement'}, {'value': 2, 'label': 'Below Expectations'},
    {'value': 3, 'label': 'Meets Expectations'}, {'value': 4, 'label': 'Exceeds Expectations'},
    {'value': 5, 'label': 'Outstanding'},
]
_STANDARD_SECTIONS = [
    {'key': 'metric_reference', 'label': 'Metric reference', 'weight': 0},
    {'key': 'what_changed', 'label': 'What changed', 'weight': 0},
    {'key': 'key_strengths', 'label': 'Key strengths', 'weight': 0},
    {'key': 'development_areas', 'label': 'Development areas', 'weight': 0},
    {'key': 'support_needed', 'label': 'Support needed', 'weight': 0},
    {'key': 'next_cycle_goal', 'label': 'Next cycle goal', 'weight': 0},
    {'key': 'overall_rating', 'label': 'Overall rating', 'weight': 100},
]


def _stage(review, cycle_status):
    if review.cancelled_at:
        return 'cancelled'
    if review.acknowledged_at:
        return 'completed' if cycle_status == 'closed' else 'acknowledged'
    for field, stage in (('published_at', 'published'), ('approved_at', 'approved'), ('hr_calibrated_at', 'final_approval'),
                         ('manager_submitted_at', 'hr_calibration'), ('self_submitted_at', 'self_review'),
                         ('returned_at', 'returned'), ('self_draft_saved_at', 'self_draft')):
        if getattr(review, field):
            return stage
    return 'not_started'


def forwards(apps, schema_editor):
    ReviewCycle = apps.get_model('performance', 'ReviewCycle')
    PerformanceReview = apps.get_model('performance', 'PerformanceReview')
    RatingScale = apps.get_model('performance', 'RatingScale')
    ReviewTemplate = apps.get_model('performance', 'ReviewTemplate')

    ReviewCycle.objects.update(requires_final_approval=False)
    for review in PerformanceReview.objects.select_related('cycle').iterator(chunk_size=500):
        changed = []
        if review.hr_calibrated_at and not review.approved_at:
            review.approved_at = review.hr_calibrated_at
            changed.append('approved_at')
        stage = _stage(review, review.cycle.status)
        if stage != review.status:
            review.status = stage
            changed.append('status')
        if changed:
            review.save(update_fields=changed)

    scale, _ = RatingScale.objects.get_or_create(
        code='STANDARD_1_5', defaults={'name': 'Standard 1-5', 'points': _STANDARD_POINTS},
    )
    ReviewTemplate.objects.get_or_create(
        code='STANDARD_REVIEW',
        defaults={'name': 'Standard Review', 'rating_scale': scale, 'sections': _STANDARD_SECTIONS, 'requires_goals': False},
    )


class Migration(migrations.Migration):

    dependencies = [
        ('performance', '0008_appraisal_workflow'),
    ]

    operations = [
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
