import csv
import io
import logging
import secrets
import smtplib
import string
from decimal import Decimal, InvalidOperation

from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone
from django.http import HttpResponse
from rest_framework import status
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView
from core.permissions import can_edit_settings, has_perm as _has_perm
from core.responses import error, first_error, get_client_ip, success

from apps.accounts.models import AuditLog, Company, User
from apps.accounts.utils import send_template_email
from apps.tenants.utils import get_current_company_code
from core.pagination import paginate, paginated_data
from core.template_context import (
    candidate_context, candidate_interview_location, company_name, onboarding_portal_url, universal_context,
)

# Login credentials are never emailed without a working link to the portal.
_PORTAL_LINK_MISSING = (
    'The onboarding portal link is not configured, so no login was sent. '
    'Set the Portal URL in Settings → Company Profile, or ask the administrator to set FRONTEND_URL.'
)
from .models import Candidate, CandidateEmail, CandidateInterview, CandidateLog, ReferralBonus, ReferralRule
from .serializers import (
    CandidateBulkImportRowSerializer,
    CandidateCreateSerializer,
    CandidateDetailSerializer,
    CandidateEmailSerializer,
    CandidateInterviewOutcomeSerializer,
    CandidateInterviewSerializer,
    CandidateListSerializer,
    CandidateNextRoundSerializer,
    CandidateUpdateSerializer,
    ReferralBonusSerializer,
    ReferralRuleSerializer,
    ReferralSubmitSerializer,
)

logger = logging.getLogger(__name__)


def _can_access_candidate(user, candidate) -> bool:
    """
    True for org-wide access (settings.edit) or users with no branch set.
    Otherwise the candidate's branch must match the user's own branch —
    a recruitment.edit/view holder should only reach candidates in their own
    branch, not company-wide, mirroring the branch scoping used for leave and
    expense requests.
    """
    if _has_perm(user, 'settings.edit'):
        return True
    user_branch = (getattr(user, 'branch', '') or '').strip()
    if not user_branch:
        return True
    candidate_branch = candidate.branch.branch_name if candidate.branch else ''
    return candidate_branch.strip().lower() == user_branch.lower()


def _candidate_scope_q(user, prefix: str = '') -> Q:
    """Queryset form of _can_access_candidate: settings.edit holders and users with no branch
    see every candidate; everyone else (incl. Branch Admins) only their own branch's.
    `prefix` points at the candidate from a related model (e.g. 'candidate__')."""
    if _has_perm(user, 'settings.edit'):
        return Q()
    user_branch = (getattr(user, 'branch', '') or '').strip()
    if not user_branch:
        return Q()
    return Q(**{f'{prefix}branch__branch_name__iexact': user_branch})


def _scoped_candidate_branch(request, *, required: bool = True):
    """
    Resolves a non-admin caller's own branch and injects it into a mutable
    copy of request.data, overriding whatever branch id the client sent —
    the frontend's own copy of this (matching the JWT's branch name string
    against a separately-fetched, active-only branch list, for a field that's
    locked/read-only in the UI anyway) is a best-effort display convenience
    that can legitimately come up empty or stale; this is the actual source
    of truth. Mirrors the read-side scoping in CandidateListCreateView.get
    and _can_access_candidate.

    Returns (data, None) to proceed, or (None, error_response) to bail out.
    required=True (creating a new candidate — no existing branch to fall
    back on) errors clearly if the caller's own account has no branch set.
    required=False (editing a candidate the caller can already access per
    _can_access_candidate, which treats a branchless non-admin as
    unrestricted) instead leaves the client's data untouched in that edge
    case, matching that same leniency rather than newly blocking the edit.
    """
    data = request.data.copy() if hasattr(request.data, 'copy') else dict(request.data)
    if _has_perm(request.user, 'settings.edit'):
        return data, None

    user_branch = (getattr(request.user, 'branch', '') or '').strip()
    if not user_branch:
        if required:
            return None, error('Your account is not assigned to a branch. Contact an administrator.')
        return data, None

    from apps.branch.models import Branch
    branch_obj = Branch.objects.filter(branch_name__iexact=user_branch).first()
    if not branch_obj:
        return None, error('Your assigned branch could not be found. Contact an administrator.')
    data['branch'] = branch_obj.id
    return data, None


_DENIED = 'You do not have permission to perform this action.'

# ─── Email helper ─────────────────────────────────────────────────────────────

def _send_candidate_email(candidate, template_slug, actor, extra_context=None):
    company      = Company.objects.first()
    company_name = company.company_name if company else ''
    subject      = f'Your application update — {candidate.position_applied}'
    sent_status  = CandidateEmail.STATUS_FAILED

    context = {
        'candidate_name':   candidate.name,
        'position':         candidate.position_applied,
        'position_applied': candidate.position_applied,
        'branch_name':      candidate.branch.branch_name if candidate.branch else '',
        'company_name':     company_name,
    }
    if extra_context:
        context.update(extra_context)

    try:
        send_template_email(
            recipient_email=candidate.email,
            template_name=template_slug,
            context=context,
        )
        sent_status = CandidateEmail.STATUS_SENT
        logger.info('Sent %s email to %s for candidate %s', template_slug, candidate.email, candidate.id)
    except Exception as exc:
        logger.exception('Failed to send %s email: %s', template_slug, exc)

    CandidateEmail.objects.create(
        candidate=candidate,
        template_used=template_slug,
        subject=subject,
        to_email=candidate.email,
        status=sent_status,
        sent_by=actor,
    )
    return sent_status


# ─── Referral email helpers ───────────────────────────────────────────────────

def _send_referral_email(candidate, template_slug, recipient_email, context, extra_attachments=None):
    """Send one referral-flow email and write CandidateEmail + CandidateLog records."""
    sent_status = CandidateEmail.STATUS_FAILED
    try:
        send_template_email(
            recipient_email=recipient_email,
            template_name=template_slug,
            context=context,
            extra_attachments=extra_attachments,
        )
        sent_status = CandidateEmail.STATUS_SENT
        logger.info('Sent %s to %s for candidate %s', template_slug, recipient_email, candidate.id)
    except Exception:
        logger.exception('Failed to send %s to %s', template_slug, recipient_email)
        CandidateLog.objects.create(
            candidate=candidate,
            log_type=CandidateLog.TYPE_ERROR,
            title=f'Email failed: {template_slug}',
            description=f'Could not deliver {template_slug} to {recipient_email}',
        )
    CandidateEmail.objects.create(
        candidate=candidate,
        template_used=template_slug,
        subject=template_slug,
        to_email=recipient_email,
        status=sent_status,
    )


def _send_referral_submission_emails(candidate):
    """Background: notify referrer + candidate when a referral is first submitted."""
    company      = Company.objects.first()
    company_name = company.company_name if company else ''
    branch_name  = candidate.branch.branch_name if candidate.branch else ''
    referrer     = candidate.referral_by
    referrer_name = (referrer.full_name or referrer.email) if referrer else ''

    # Email A — to the referring employee
    if referrer and referrer.email:
        _send_referral_email(
            candidate=candidate,
            template_slug='referral_submitted_referrer',
            recipient_email=referrer.email,
            context={
                'referrer_name':    referrer_name,
                'candidate_name':   candidate.name,
                'position_applied': candidate.position_applied,
                'branch_name':      branch_name,
                'company_name':     company_name,
            },
        )

    # Email B — to the referred candidate
    _send_referral_email(
        candidate=candidate,
        template_slug='referral_submitted_candidate',
        recipient_email=candidate.email,
        context={
            'candidate_name':   candidate.name,
            'referrer_name':    referrer_name,
            'position_applied': candidate.position_applied,
            'company_name':     company_name,
        },
    )


def _send_interview_scheduled_emails(candidate):
    """Background: notify referred candidate + referrer when interview_date is first set."""
    context = {**universal_context(), **candidate_context(candidate)}
    referrer     = candidate.referral_by
    referrer_name = (referrer.full_name or referrer.email) if referrer else ''
    ics = _build_interview_ics(candidate)

    # Email A — to the referred candidate
    _send_referral_email(
        candidate=candidate,
        template_slug='referral_interview_scheduled_candidate',
        recipient_email=candidate.email,
        context=context,
        extra_attachments=[ics] if ics else None,
    )

    # Email B — to the referring employee (no calendar invite — it's not their interview)
    if referrer and referrer.email:
        _send_referral_email(
            candidate=candidate,
            template_slug='referral_interview_scheduled_referrer',
            recipient_email=referrer.email,
            context={**context, 'referrer_name': referrer_name},
        )


def _send_interview_scheduled_email_general(candidate):
    """Background: notify a non-referred candidate when their interview date is first set."""
    context = {**universal_context(), **candidate_context(candidate)}
    ics = _build_interview_ics(candidate)

    _send_referral_email(
        candidate=candidate,
        template_slug='interview_scheduled_candidate',
        recipient_email=candidate.email,
        context=context,
        extra_attachments=[ics] if ics else None,
    )


# ─── Interviewer + cancellation emails ────────────────────────────────────────
# Sent through _send_referral_email, so every attempt is in Email Logs (CandidateEmail).

_CANDIDATE_INVITE_TEMPLATES = ('interview_scheduled_candidate', 'referral_interview_scheduled_candidate')
_CANDIDATE_CANCEL_TEMPLATE  = 'interview_cancelled_candidate'
_INTERVIEWER_INVITE_TEMPLATE = 'interview_scheduled_interviewer'
_INTERVIEWER_CANCEL_TEMPLATE = 'interview_cancelled_interviewer'

_INTERVIEWER_NOTICES = {
    'assigned':   'You have been assigned to take the interview below.',
    'updated':    'The details of the interview below have been updated.',
    'cancelled':  'The interview below has been cancelled. Your participation is no longer required.',
    'reassigned': 'The interview below has been assigned to another interviewer. '
                  'Your participation is no longer required.',
}

# Namespace for pg_advisory_xact_lock(int, int): "interview cancellation, by candidate".
_CANCEL_LOCK_NAMESPACE = 731_407


def _interviewer_recipient(user):
    return user if user is not None and user.is_active and user.email else None


def _send_interviewer_invitation(candidate, notice):
    """Interview details (with the calendar invite) to the candidate's current interviewer."""
    interviewer = _interviewer_recipient(candidate.interviewer)
    if interviewer is None:
        return
    ics = _build_interview_ics(candidate)
    _send_referral_email(
        candidate=candidate,
        template_slug=_INTERVIEWER_INVITE_TEMPLATE,
        recipient_email=interviewer.email,
        context={**universal_context(), **candidate_context(candidate),
                 'interview_notice': _INTERVIEWER_NOTICES[notice]},
        extra_attachments=[ics] if ics else None,
    )


def _deliver_interview_emails(candidate_id, notify_candidate=True, interviewer_id=None, interviewer_notice='assigned'):
    """
    Body of send_interview_scheduled_emails_task. The candidate (and referrer) emails are the
    existing ones, unchanged. The interviewer is emailed only while still assigned and while the
    interview is still ahead and undecided — a later edit or decision queues its own emails.
    """
    try:
        candidate = Candidate.objects.select_related('branch', 'referral_by', 'interviewer').get(pk=candidate_id)
    except Candidate.DoesNotExist:
        logger.warning('Interview emails: candidate %s no longer exists — skipping.', candidate_id)
        return 'skipped_missing'

    if notify_candidate:
        if candidate.referral_by_id:
            _send_interview_scheduled_emails(candidate)
        else:
            _send_interview_scheduled_email_general(candidate)

    if (interviewer_id and candidate.interviewer_id == interviewer_id and candidate.interview_date
            and candidate.status not in _DECIDED_STATUSES and not _interview_schedule_passed(candidate)):
        _send_interviewer_invitation(candidate, interviewer_notice)
    return 'sent'


def _awaits_cancellation(candidate, email, invite_templates, cancel_template):
    """
    True when `email` was sent an invitation for this candidate and no cancellation since.
    Keeps cancellations to people who were actually invited (so interviews scheduled before
    interviewer emails existed do not produce them) and never sends one twice.
    """
    from django.db.models import Max
    sent = CandidateEmail.objects.filter(candidate=candidate, to_email__iexact=email,
                                         status=CandidateEmail.STATUS_SENT)
    last_invite = sent.filter(template_used__in=invite_templates).aggregate(m=Max('sent_at'))['m']
    if last_invite is None:
        return False
    last_cancel = sent.filter(template_used=cancel_template).aggregate(m=Max('sent_at'))['m']
    return last_cancel is None or last_cancel < last_invite


def _deliver_interview_cancellation(candidate_id, interview, reason='cancelled', notify_candidate=True):
    """
    Body of send_interview_cancelled_emails_task. `interview` is the cancelled interview as it was
    (see _interview_snapshot) — Reopen has already cleared it from the candidate. Nothing is sent
    for an interview that has already taken place. An advisory lock serialises cancellations of
    one candidate, so a Reject followed quickly by Reopen cannot email anyone twice.
    """
    import datetime as _dt
    from django.db import connection

    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute('SELECT pg_advisory_xact_lock(%s, hashtext(%s))',
                           [_CANCEL_LOCK_NAMESPACE, f'{connection.schema_name}:{candidate_id}'])
        try:
            candidate = Candidate.objects.get(pk=candidate_id)
        except Candidate.DoesNotExist:
            return 'skipped_missing'

        # The cancelled interview's details, on this in-memory instance only (never saved).
        candidate.interview_date   = _dt.date.fromisoformat(interview['interview_date'])
        candidate.interview_time   = (_dt.time.fromisoformat(interview['interview_time'])
                                      if interview.get('interview_time') else None)
        candidate.interview_mode   = interview.get('interview_mode') or ''
        candidate.meeting_link     = interview.get('meeting_link') or ''
        candidate.branch_id        = interview.get('branch_id')
        candidate.interviewer_id   = interview.get('interviewer_id')
        candidate.position_applied = interview.get('position_applied') or candidate.position_applied
        if _interview_schedule_passed(candidate):
            return 'skipped_past'

        context = {**universal_context(), **candidate_context(candidate)}
        if notify_candidate and candidate.email and _awaits_cancellation(
                candidate, candidate.email, _CANDIDATE_INVITE_TEMPLATES, _CANDIDATE_CANCEL_TEMPLATE):
            _send_referral_email(candidate=candidate, template_slug=_CANDIDATE_CANCEL_TEMPLATE,
                                 recipient_email=candidate.email, context=context)
        interviewer = _interviewer_recipient(candidate.interviewer)
        if interviewer is not None and _awaits_cancellation(
                candidate, interviewer.email, (_INTERVIEWER_INVITE_TEMPLATE,), _INTERVIEWER_CANCEL_TEMPLATE):
            _send_referral_email(candidate=candidate, template_slug=_INTERVIEWER_CANCEL_TEMPLATE,
                                 recipient_email=interviewer.email,
                                 context={**context, 'interview_notice': _INTERVIEWER_NOTICES[reason]})
    return 'sent'


_ICS_ESCAPE = str.maketrans({',': '\\,', ';': '\\;', '\n': '\\n'})


def _build_interview_ics(candidate):
    """
    Build a minimal .ics calendar invite for the candidate's interview, so it
    lands directly on their calendar instead of relying on them to remember
    the email. Returns None when there's no interview_date to build from.

    interview_date/interview_time are naive values in the company's operating
    timezone (IST — matching apps/attendance's own convention elsewhere in
    this codebase); converted to UTC for DTSTART/DTEND so every calendar
    client reads them correctly without an embedded VTIMEZONE block.
    """
    if not candidate.interview_date:
        return None

    from datetime import datetime, time as dt_time, timedelta
    from zoneinfo import ZoneInfo

    IST = ZoneInfo('Asia/Kolkata')
    UTC = ZoneInfo('UTC')
    start_time = candidate.interview_time or dt_time(hour=10)
    start_dt = datetime.combine(candidate.interview_date, start_time, tzinfo=IST)
    end_dt   = start_dt + timedelta(minutes=30)

    def _fmt(dt):
        return dt.astimezone(UTC).strftime('%Y%m%dT%H%M%SZ')

    location    = candidate_interview_location(candidate).translate(_ICS_ESCAPE)
    summary     = f'Interview — {candidate.position_applied}'.translate(_ICS_ESCAPE)
    description = f'Interview for {candidate.position_applied} at {company_name()}.'.translate(_ICS_ESCAPE)

    ics_text = '\r\n'.join([
        'BEGIN:VCALENDAR',
        'VERSION:2.0',
        'PRODID:-//Royal HRMS//Interview Scheduling//EN',
        'CALSCALE:GREGORIAN',
        'METHOD:PUBLISH',
        'BEGIN:VEVENT',
        f'UID:interview-{candidate.id}@royalhrms',
        f'DTSTAMP:{_fmt(datetime.now(UTC))}',
        f'DTSTART:{_fmt(start_dt)}',
        f'DTEND:{_fmt(end_dt)}',
        f'SUMMARY:{summary}',
        f'DESCRIPTION:{description}',
        f'LOCATION:{location}',
        'END:VEVENT',
        'END:VCALENDAR',
        '',
    ])
    return ('interview_invite.ics', ics_text.encode('utf-8'), 'text/calendar')


_PRE_INTERVIEW_STATUSES = (Candidate.STATUS_PENDING, Candidate.STATUS_SCREENING)
_INTERVIEW_STATUSES = (Candidate.STATUS_INTERVIEW_SCHEDULED, Candidate.STATUS_INTERVIEW_DONE)
_DECIDED_STATUSES = (Candidate.STATUS_SELECTED, Candidate.STATUS_REJECTED,
                     Candidate.STATUS_OFFER_SENT, Candidate.STATUS_CONVERTED)


def _advance_status_on_interview_scheduled(candidate):
    """
    Move a Pending or Screening candidate to "Interview Scheduled" once an
    interview_date is set. This is how a candidate reaches that status: the
    status dropdown opens the interview form instead of setting it directly
    (see CandidateStatusView). Without it, a candidate can receive the
    interview-scheduled email while the pipeline still shows "Pending" or
    "Screening". Never overwrites a later pipeline stage (e.g. rescheduling
    someone already "selected" shouldn't regress their status).
    """
    if not candidate.interview_date or candidate.status not in _PRE_INTERVIEW_STATUSES:
        return
    # Correcting a Screening candidate's date to one already past records history,
    # it does not schedule an interview (no invitation is sent for it either).
    if candidate.status == Candidate.STATUS_SCREENING and _interview_schedule_passed(candidate):
        return
    candidate.status = Candidate.STATUS_INTERVIEW_SCHEDULED
    candidate.save(update_fields=['status'])


# interview_date / interview_time are naive values in IST (see _build_interview_ics).
_INTERVIEW_TZ = 'Asia/Kolkata'


def _interview_now():
    from zoneinfo import ZoneInfo
    return timezone.now().astimezone(ZoneInfo(_INTERVIEW_TZ))


def _interview_not_yet_held(candidate):
    """
    True when no interview is recorded, or its date / time is still ahead (IST).
    A date of today with no time counts as held — there is nothing to compare against.
    """
    if not candidate.interview_date:
        return True
    now = _interview_now()
    if candidate.interview_date != now.date():
        return candidate.interview_date > now.date()
    return candidate.interview_time is not None and candidate.interview_time > now.time()


def _interview_schedule_passed(candidate):
    """True when the recorded interview date / time is already behind us (IST)."""
    if not candidate.interview_date:
        return False
    now = _interview_now()
    if candidate.interview_date != now.date():
        return candidate.interview_date < now.date()
    return candidate.interview_time is not None and candidate.interview_time <= now.time()


# ─── Interview rounds ─────────────────────────────────────────────────────────
# The candidate's interview_* fields are the current round; CandidateInterview keeps
# every round. Only the open (not closed) round follows edits to the candidate.

def _round_values(candidate):
    return {
        'position_applied': candidate.position_applied or '',
        'interview_date':   candidate.interview_date,
        'interview_time':   candidate.interview_time,
        'interviewer_id':   candidate.interviewer_id,
        'interview_mode':   candidate.interview_mode or '',
        'meeting_link':     candidate.meeting_link or '',
    }


def _open_round(candidate):
    return candidate.interviews.filter(is_closed=False).order_by('-round_no').first()


def _next_round_no(candidate):
    last = candidate.interviews.order_by('-round_no').values_list('round_no', flat=True).first()
    return (last or 0) + 1


def _sync_current_round(candidate, user=None):
    """
    Mirror the candidate's interview details into its open round, or start a round when an
    interview is scheduled and none is open. Closed rounds are never changed.
    """
    values = _round_values(candidate)
    current = _open_round(candidate)
    if current is None:
        if candidate.interview_date is None:
            return None
        return CandidateInterview.objects.create(
            candidate=candidate, round_no=_next_round_no(candidate), created_by=user, **values,
        )
    changed = [f for f, v in values.items() if getattr(current, f) != v]
    if changed:
        for f in changed:
            setattr(current, f, values[f])
        current.save(update_fields=changed + ['updated_at'])
    return current


def _fmt_schedule(date, time):
    if not date:
        return 'not scheduled'
    return f"{date.strftime('%d %b %Y')}{time.strftime(', %H:%M') if time else ''}"


def _log_schedule_change(candidate, old_date, old_time, user):
    """Record a first schedule or a reschedule of the current round in the activity log."""
    if (old_date, old_time) == (candidate.interview_date, candidate.interview_time):
        return
    current = _open_round(candidate)
    label = f'Round {current.round_no}' if current else 'Interview'
    actor = user.full_name or user.email
    if old_date is None:
        title, desc = 'Interview scheduled', f'{label}: {_fmt_schedule(candidate.interview_date, candidate.interview_time)}.'
    else:
        title = 'Interview rescheduled'
        desc = (f'{label}: {_fmt_schedule(old_date, old_time)} → '
                f'{_fmt_schedule(candidate.interview_date, candidate.interview_time)}.')
    CandidateLog.objects.create(candidate=candidate, log_type=CandidateLog.TYPE_INFO,
                                title=title, description=f'{desc} By {actor}.')


def _interview_snapshot(candidate):
    """The candidate's current interview, JSON-safe (it travels to the Celery tasks)."""
    return {
        'interview_date':   candidate.interview_date.isoformat() if candidate.interview_date else None,
        'interview_time':   candidate.interview_time.isoformat() if candidate.interview_time else None,
        'interview_mode':   candidate.interview_mode or '',
        'meeting_link':     candidate.meeting_link or '',
        'branch_id':        candidate.branch_id,
        'interviewer_id':   candidate.interviewer_id,
        'position_applied': candidate.position_applied or '',
    }


def _interview_details(snapshot):
    """What the invitation tells people: when, how, and where (the branch address for in-person)."""
    return (snapshot['interview_date'], snapshot['interview_time'], snapshot['interview_mode'],
            snapshot['meeting_link'],
            snapshot['branch_id'] if snapshot['interview_mode'] == Candidate.MODE_IN_PERSON else None)


def _queue_after_commit(task, task_name, candidate_id, **kwargs):
    from django.db import connection

    def _dispatch(schema_name=connection.schema_name):
        try:
            # retry=False + ignore_result=True — see the referral-submission
            # dispatch above for why: apply_async() otherwise subscribes to
            # a Redis pub/sub result channel nothing here reads, retrying up
            # to 20 times against the result backend if Redis is unreachable.
            task.apply_async(args=[schema_name, candidate_id], kwargs=kwargs, retry=False, ignore_result=True)
        except Exception as exc:
            logger.error('Failed to queue %s for candidate %s: %s', task_name, candidate_id, exc, exc_info=True)

    transaction.on_commit(_dispatch)


def _fire_interview_date_emails_if_needed(candidate, old=None):
    """
    Queue the interview emails, after commit, for what the save changed. `old` is
    _interview_snapshot() taken before the save; None means a new interview (create, next round).

    * date, time, mode, meeting link or (in-person) branch changed, or a new interview:
      the candidate (and referrer) get the existing invitation, the interviewer theirs;
    * only the interviewer changed: the new interviewer is invited, nobody else is emailed;
    * an interviewer replaced on an upcoming interview is told they are no longer needed.

    Other edits send nothing, and nothing is sent once a decision has been made.
    """
    if candidate.interview_date is None:
        return
    # No invitation once a decision has been made — the candidate would be invited to an
    # interview after being selected / rejected / sent a portal login.
    if candidate.status in _DECIDED_STATUSES:
        return
    new = _interview_snapshot(candidate)
    details_changed = old is None or _interview_details(old) != _interview_details(new)
    interviewer_changed = old is not None and old['interviewer_id'] != new['interviewer_id']
    if not details_changed and not interviewer_changed:
        return

    from apps.recruitment.tasks import send_interview_cancelled_emails_task, send_interview_scheduled_emails_task

    if interviewer_changed and old['interviewer_id'] and old['interview_date']:
        # The cancellation task skips an interview that has already taken place.
        _queue_after_commit(send_interview_cancelled_emails_task, 'interview-reassigned email', candidate.pk,
                            interview=old, reason='reassigned', notify_candidate=False)
    # A correction recording when an interview already took place — inviting anyone to it
    # now would be wrong.
    if _interview_schedule_passed(candidate):
        return
    interviewer_id = candidate.interviewer_id if candidate.interviewer_id else None
    if not details_changed and interviewer_id is None:
        return
    _queue_after_commit(send_interview_scheduled_emails_task, 'interview-scheduled email', candidate.pk,
                        notify_candidate=details_changed, interviewer_id=interviewer_id,
                        interviewer_notice='assigned' if old is None or interviewer_changed else 'updated')


def _queue_interview_cancellation(candidate):
    """
    On Reject / Reopen: tell the candidate and the interviewer that an upcoming interview is
    off. Call before the interview fields are cleared; the email goes out after commit.
    """
    if candidate.interview_date is None or _interview_schedule_passed(candidate):
        return
    from apps.recruitment.tasks import send_interview_cancelled_emails_task
    _queue_after_commit(send_interview_cancelled_emails_task, 'interview-cancelled email', candidate.pk,
                        interview=_interview_snapshot(candidate), reason='cancelled', notify_candidate=True)


# ─── Candidate List + Create ──────────────────────────────────────────────────

def _with_existing_candidate_link(user, errors, data):
    """
    Add the existing candidate's id to a duplicate-email error, only for a user who may open
    that candidate (same check as viewing it). Nobody gets the candidate's name or status here.
    """
    out = dict(errors)
    email_errors = errors.get('email') or []
    if not any(getattr(e, 'code', '') == 'duplicate_email' for e in email_errors):
        return out
    out['code'] = 'duplicate_email'
    existing = Candidate.objects.select_related('branch').filter(
        email__iexact=(data.get('email') or '').strip()).first()
    if existing and _has_perm(user, 'recruitment.view') and _can_access_candidate(user, existing):
        out['existing_candidate_id'] = existing.pk
    return out


class CandidateListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _has_perm(request.user, 'recruitment.view'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)

        qs = Candidate.objects.select_related('interviewer', 'referral_by', 'added_by', 'branch').all()

        # Non-admin users are locked to their own branch — the branch query
        # param (used for the admin branch-picker dropdown) is only honoured
        # for settings.edit holders, mirroring leave/expense list scoping.
        is_admin = _has_perm(request.user, 'settings.edit')
        user_branch = (getattr(request.user, 'branch', '') or '').strip()
        if not is_admin and user_branch:
            qs = qs.filter(branch__branch_name__iexact=user_branch)

        if s := request.query_params.get('status'):
            if s in {value for value, _label in Candidate.STATUS_CHOICES}:
                qs = qs.filter(status=s)

        if b := request.query_params.get('branch'):
            if is_admin:
                try:
                    qs = qs.filter(branch_id=int(b))
                except (ValueError, TypeError):
                    pass

        if 'source' in request.query_params:
            src = request.query_params.get('source')
            if src in {value for value, _label in Candidate.SOURCE_CHOICES}:
                qs = qs.filter(source=src)

        if q := request.query_params.get('search'):
            qs = qs.filter(
                Q(name__icontains=q) | Q(email__icontains=q) | Q(position_applied__icontains=q)
            )

        try:
            page_num  = max(1, int(request.query_params.get('page', 1)))
            page_size = min(50, max(1, int(request.query_params.get('page_size', 10))))
        except (ValueError, TypeError):
            page_num, page_size = 1, 10

        paginator = Paginator(qs, page_size)
        page_obj  = paginator.get_page(page_num)

        return success('Candidates retrieved.', data={
            'count':          paginator.count,
            'page':           page_obj.number,
            'page_size':      page_size,
            'total_pages':    paginator.num_pages,
            'status_choices': CandidateStatusView._STATUS_CHOICES,
            'source_choices': [{'value': v, 'label': l} for v, l in Candidate.SOURCE_CHOICES],
            'results':        CandidateListSerializer(page_obj.object_list, many=True).data,
        })

    def post(self, request):
        if not _has_perm(request.user, 'recruitment.create'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)

        # Non-admin users are locked to their own branch — same scoping as
        # get() above (see _scoped_candidate_branch).
        data, branch_err = _scoped_candidate_branch(request)
        if branch_err:
            return branch_err

        serializer = CandidateCreateSerializer(data=data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors),
                         data=_with_existing_candidate_link(request.user, serializer.errors, data))

        with transaction.atomic():
            candidate = serializer.save(added_by=request.user, source=Candidate.SOURCE_MANUAL)
            _advance_status_on_interview_scheduled(candidate)
            _sync_current_round(candidate, request.user)

            CandidateLog.objects.create(
                candidate=candidate,
                log_type=CandidateLog.TYPE_INFO,
                title='Added to interview list',
                description=f'Added by {request.user.full_name or request.user.email}',
            )
            AuditLog.objects.create(
                user=request.user, action='candidate_created', module='recruitment',
                object_id=str(candidate.pk),
                changes={'name': candidate.name, 'position': candidate.position_applied},
                branch=candidate.branch.branch_name if candidate.branch else '',
                ip_address=get_client_ip(request),
            )
        _fire_interview_date_emails_if_needed(candidate)
        logger.info('Candidate %s created by %s', candidate.id, request.user.email)
        return success('Candidate added to interview list.', data=CandidateListSerializer(candidate).data,
                  http_status=status.HTTP_201_CREATED)

    def put(self, request):
        return error(
            f'PUT is not supported on {request.path}. '
            'Use PUT /candidates/<id>/ to update a specific candidate.',
            http_status=status.HTTP_405_METHOD_NOT_ALLOWED,
        )

    def patch(self, request):
        return error(
            f'PATCH is not supported on {request.path}. '
            'Use PATCH /candidates/<id>/ to partially update a specific candidate.',
            http_status=status.HTTP_405_METHOD_NOT_ALLOWED,
        )

    def delete(self, request):
        """Bulk delete candidates by ID list. Skips converted / portal-credentials-sent candidates."""
        if not _has_perm(request.user, 'recruitment.delete'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)

        ids = request.data.get('ids')
        if not ids or not isinstance(ids, list):
            return error('Provide a non-empty list of candidate IDs in "ids".',
                         http_status=status.HTTP_400_BAD_REQUEST)
        try:
            ids = [int(i) for i in ids]
        except (ValueError, TypeError):
            return error('All values in "ids" must be integers.',
                         http_status=status.HTTP_400_BAD_REQUEST)
        if len(ids) > 100:
            return error('Cannot delete more than 100 candidates at once.',
                         http_status=status.HTTP_400_BAD_REQUEST)

        qs        = Candidate.objects.filter(_candidate_scope_q(request.user), pk__in=ids)
        if qs.count() != len(set(ids)):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        deletable = qs.exclude(status=Candidate.STATUS_CONVERTED).exclude(portal_credentials_sent=True)
        skipped   = qs.count() - deletable.count()

        if deletable.count() == 0:
            return error(
                'No deletable candidates found. Converted candidates and those with '
                'portal credentials already sent cannot be deleted.',
                http_status=status.HTTP_409_CONFLICT,
            )

        for candidate in deletable:
            AuditLog.objects.create(
                user=request.user, action='candidate_deleted', module='recruitment',
                object_id=str(candidate.pk),
                changes={'name': candidate.name},
                branch=candidate.branch.branch_name if candidate.branch else '',
                ip_address=get_client_ip(request),
            )
        count = deletable.count()
        deletable.delete()

        msg = f'{count} candidate(s) deleted.'
        if skipped:
            msg += f' {skipped} skipped (converted or portal credentials sent).'
        logger.info('%s by %s', msg, request.user.email)
        return success(msg)


# ─── Candidate Detail ─────────────────────────────────────────────────────────

class CandidateDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def _get(self, pk):
        try:
            return Candidate.objects.select_related(
                'interviewer', 'referral_by', 'added_by', 'branch'
            ).prefetch_related('logs').get(pk=pk)
        except Candidate.DoesNotExist:
            return None

    def get(self, request, pk):
        if not _has_perm(request.user, 'recruitment.view'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        candidate = self._get(pk)
        if not candidate:
            return error('Candidate not found.', http_status=status.HTTP_404_NOT_FOUND)
        if not _can_access_candidate(request.user, candidate):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        return success('Candidate retrieved.', data=CandidateDetailSerializer(candidate).data)

    def put(self, request, pk):
        if not _has_perm(request.user, 'recruitment.edit'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        candidate = self._get(pk)
        if not candidate:
            return error('Candidate not found.', http_status=status.HTTP_404_NOT_FOUND)
        if not _can_access_candidate(request.user, candidate):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        if candidate.status == Candidate.STATUS_CONVERTED:
            return error('Cannot edit a candidate who has already been converted to an employee.')

        data, branch_err = _scoped_candidate_branch(request, required=False)
        if branch_err:
            return branch_err

        serializer = CandidateUpdateSerializer(candidate, data=data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors), data=serializer.errors,
                         http_status=status.HTTP_422_UNPROCESSABLE_ENTITY)
        old_interview_date = candidate.interview_date
        old_interview_time = candidate.interview_time
        old_interview      = _interview_snapshot(candidate)
        try:
            updated = serializer.save()
        except Exception as exc:
            logger.error('CandidateDetailView PUT failed pk=%s: %s', pk, exc, exc_info=True)
            return error('Failed to update candidate. Please try again.',
                         http_status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        _advance_status_on_interview_scheduled(updated)
        _sync_current_round(updated, request.user)
        _log_schedule_change(updated, old_interview_date, old_interview_time, request.user)
        AuditLog.objects.create(
            user=request.user, action='candidate_updated', module='recruitment',
            object_id=str(updated.pk),
            changes={k: v for k, v in request.data.items()},
            branch=updated.branch.branch_name if updated.branch else '',
            ip_address=get_client_ip(request),
        )
        _fire_interview_date_emails_if_needed(updated, old_interview)
        logger.info('Candidate %s fully updated by %s', pk, request.user.email)
        return success('Candidate updated.', data=CandidateDetailSerializer(updated).data)

    def patch(self, request, pk):
        if not _has_perm(request.user, 'recruitment.edit'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        candidate = self._get(pk)
        if not candidate:
            return error('Candidate not found.', http_status=status.HTTP_404_NOT_FOUND)
        if not _can_access_candidate(request.user, candidate):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        if candidate.status == Candidate.STATUS_CONVERTED:
            return error('Cannot edit a candidate who has already been converted to an employee.')

        data, branch_err = _scoped_candidate_branch(request, required=False)
        if branch_err:
            return branch_err

        serializer = CandidateUpdateSerializer(candidate, data=data, partial=True)
        if not serializer.is_valid():
            return error(first_error(serializer.errors), data=serializer.errors,
                         http_status=status.HTTP_422_UNPROCESSABLE_ENTITY)
        old_interview_date = candidate.interview_date
        old_interview_time = candidate.interview_time
        old_interview      = _interview_snapshot(candidate)
        try:
            updated = serializer.save()
        except Exception as exc:
            logger.error('CandidateDetailView PATCH failed pk=%s: %s', pk, exc, exc_info=True)
            return error('Failed to update candidate. Please try again.',
                         http_status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        _advance_status_on_interview_scheduled(updated)
        _sync_current_round(updated, request.user)
        _log_schedule_change(updated, old_interview_date, old_interview_time, request.user)
        AuditLog.objects.create(
            user=request.user, action='candidate_updated', module='recruitment',
            object_id=str(updated.pk),
            changes={k: v for k, v in request.data.items()},
            branch=updated.branch.branch_name if updated.branch else '',
            ip_address=get_client_ip(request),
        )
        _fire_interview_date_emails_if_needed(updated, old_interview)
        logger.info('Candidate %s partially updated by %s', pk, request.user.email)
        return success('Candidate updated.', data=CandidateDetailSerializer(updated).data)

    def delete(self, request, pk):
        if not _has_perm(request.user, 'recruitment.delete'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        candidate = self._get(pk)
        if not candidate:
            return error('Candidate not found.', http_status=status.HTTP_404_NOT_FOUND)
        if not _can_access_candidate(request.user, candidate):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        if candidate.status == Candidate.STATUS_CONVERTED:
            return error(
                'Cannot delete a candidate who has been converted to an employee.',
                http_status=status.HTTP_409_CONFLICT,
            )
        if candidate.portal_credentials_sent:
            return error(
                'Cannot delete a candidate whose portal login has already been sent. '
                'Deactivate their portal account first.',
                http_status=status.HTTP_409_CONFLICT,
            )
        name = candidate.name
        cand_branch = candidate.branch.branch_name if candidate.branch else ''
        try:
            candidate.delete()
        except Exception as exc:
            logger.error('CandidateDetailView DELETE failed pk=%s: %s', pk, exc, exc_info=True)
            return error('Failed to delete candidate. Please try again.',
                         http_status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        AuditLog.objects.create(
            user=request.user, action='candidate_deleted', module='recruitment',
            object_id=str(pk),
            changes={'name': name},
            branch=cand_branch,
            ip_address=get_client_ip(request),
        )
        logger.info('Candidate "%s" (pk=%s) deleted by %s', name, pk, request.user.email)
        return success(f'Candidate "{name}" deleted successfully.')

    def post(self, request, pk):
        return self.put(request, pk)


# ─── Status choices (no pk needed — same for all candidates) ─────────────────

class CandidateStatusChoicesView(APIView):
    """GET /api/recruitment/candidates/status-choices/
    Returns the list of selectable statuses for the frontend dropdown.
    Call this ONCE on page load — choices never vary per candidate.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _has_perm(request.user, 'recruitment.view'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        return success(
            'Status choices retrieved.',
            data=CandidateStatusView._STATUS_CHOICES,
        )


# ─── Mark Selected / Rejected ─────────────────────────────────────────────────

class CandidateStatusView(APIView):
    permission_classes = [IsAuthenticated]

    # Statuses available in the dropdown — excludes system-managed ones
    # (OFFER_SENT is set by portal login flow; CONVERTED is set by onboarding approval)
    _STATUS_CHOICES = [
        {'value': Candidate.STATUS_PENDING,             'label': 'Pending'},
        {'value': Candidate.STATUS_SCREENING,           'label': 'Screening'},
        {'value': Candidate.STATUS_INTERVIEW_SCHEDULED, 'label': 'Interview Scheduled'},
        {'value': Candidate.STATUS_INTERVIEW_DONE,      'label': 'Interview Done'},
        {'value': Candidate.STATUS_SELECTED,            'label': 'Selected'},
        {'value': Candidate.STATUS_REJECTED,            'label': 'Rejected'},
    ]
    _VALID_STATUS_VALUES = frozenset(c['value'] for c in _STATUS_CHOICES)

    def patch(self, request, pk):
        if not _has_perm(request.user, 'recruitment.edit'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)

        try:
            candidate = Candidate.objects.select_related('branch').get(pk=pk)
        except Candidate.DoesNotExist:
            return error('Candidate not found.', http_status=status.HTTP_404_NOT_FOUND)
        if not _can_access_candidate(request.user, candidate):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)

        new_status = request.data.get('status')
        if new_status not in self._VALID_STATUS_VALUES:
            valid_labels = ', '.join(c['label'] for c in self._STATUS_CHOICES)
            return error(f'Invalid status. Choose from: {valid_labels}.')

        if candidate.status == Candidate.STATUS_CONVERTED:
            return error('Cannot change status of a converted candidate.')
        # Re-saving the same status would re-send the selection / rejection email.
        if new_status == candidate.status:
            return error(f'{candidate.name} is already {candidate.get_status_display()}.')
        # "Interview Scheduled" needs the interview details. Saving them through the
        # candidate form (Edit) sets this status and sends the invitation; `code` lets
        # the frontend open that form instead.
        if new_status == Candidate.STATUS_INTERVIEW_SCHEDULED and not candidate.interview_date:
            return error('Add the interview date and details to schedule the interview.',
                         data={'code': 'interview_details_required'})
        # Once an interview is scheduled the candidate does not go back to Pending or
        # Screening: change the interview through Edit, or mark the candidate Rejected.
        if new_status in _PRE_INTERVIEW_STATUSES and candidate.status in _INTERVIEW_STATUSES:
            return error(f'{candidate.name} is already at {candidate.get_status_display()}. '
                         'Use Edit to change the interview, or mark the candidate Rejected.',
                         data={'code': 'invalid_transition'})
        # An interview that is not recorded, or still ahead, cannot be marked done or decided on.
        # The frontend shows the same check; `code` lets it offer "Edit Interview Details".
        if (new_status in (Candidate.STATUS_INTERVIEW_DONE, Candidate.STATUS_SELECTED)
                and _interview_not_yet_held(candidate)):
            message = ('No interview date is recorded for this candidate. Add the interview details first.'
                       if not candidate.interview_date else
                       'The scheduled interview has not taken place yet. If it was held earlier, '
                       'update the interview date and time first.')
            return error(message, data={
                'code':           'interview_not_yet_held',
                'interview_date': candidate.interview_date.isoformat() if candidate.interview_date else None,
                'interview_time': candidate.interview_time.strftime('%H:%M') if candidate.interview_time else None,
            })

        remarks    = request.data.get('remarks', '')
        actor_name = request.user.full_name or request.user.email

        candidate.status = new_status
        candidate.save(update_fields=['status', 'updated_at'])
        if new_status == Candidate.STATUS_REJECTED:
            # An upcoming interview is off: candidate and interviewer are told after commit.
            _queue_interview_cancellation(candidate)

        CandidateLog.objects.create(
            candidate=candidate,
            log_type=(CandidateLog.TYPE_SUCCESS
                      if new_status not in (Candidate.STATUS_REJECTED,)
                      else CandidateLog.TYPE_ERROR),
            title=f'Status changed to {new_status.replace("_", " ").title()}',
            description=f'By {actor_name}. {remarks}'.strip('. '),
        )

        # Send email only for selected or rejected transitions
        email_sent = False
        if new_status in (Candidate.STATUS_SELECTED, Candidate.STATUS_REJECTED):
            # Always the matching decision template — a caller-supplied template name is not accepted.
            template_slug = 'candidate_selected' if new_status == Candidate.STATUS_SELECTED else 'candidate_rejected'
            email_status  = _send_candidate_email(candidate, template_slug, request.user)
            email_sent    = (email_status == CandidateEmail.STATUS_SENT)
            CandidateLog.objects.create(
                candidate=candidate,
                log_type=(CandidateLog.TYPE_SUCCESS if email_sent else CandidateLog.TYPE_WARN),
                title=('Notification email sent'
                       if email_sent
                       else 'Email failed — check SMTP settings'),
                description=f'Template: {template_slug}',
            )

        # Note: referral bonus auto-creation on conversion lives in
        # OnboardingApprovalView (apps/accounts/views.py) — STATUS_CONVERTED
        # is never a reachable value here (excluded from _VALID_STATUS_VALUES
        # above), since candidates are only ever converted via onboarding
        # approval, not through this status-change endpoint.

        AuditLog.objects.create(
            user=request.user, action=f'candidate_{new_status}', module='recruitment',
            object_id=str(candidate.pk),
            changes={'name': candidate.name, 'status': new_status},
            branch=candidate.branch.branch_name if candidate.branch else '',
            ip_address=get_client_ip(request),
        )

        status_label = new_status.replace('_', ' ').title()
        if email_sent:
            msg = f'{candidate.name} marked as {status_label}. Notification email sent.'
        elif new_status in (Candidate.STATUS_SELECTED, Candidate.STATUS_REJECTED):
            msg = f'{candidate.name} marked as {status_label}. Email could not be sent — check SMTP settings.'
        else:
            msg = f'{candidate.name} marked as {status_label}.'

        return success(
            msg,
            data=CandidateListSerializer(candidate).data,
        )

    def get(self, request, pk):
        """Return current status + dropdown choices for the frontend select element."""
        if not _has_perm(request.user, 'recruitment.view'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        try:
            candidate = Candidate.objects.prefetch_related('logs').select_related('branch').get(pk=pk)
        except Candidate.DoesNotExist:
            return error('Candidate not found.', http_status=status.HTTP_404_NOT_FOUND)
        if not _can_access_candidate(request.user, candidate):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)

        # Status change history from logs, newest first
        history = [
            {
                'title':      log.title,
                'log_type':   log.log_type,
                'description': log.description,
                'created_at': log.created_at,
            }
            for log in candidate.logs.filter(title__icontains='status').order_by('-created_at')[:10]
        ]

        return success('Status retrieved.', data={
            'id':             candidate.pk,
            'name':           candidate.name,
            'current_status': candidate.status,
            'updated_at':     candidate.updated_at,
            'choices':        self._STATUS_CHOICES,   # ready-made for <select> / dropdown
            'history':        history,
        })

    def post(self, request, pk):
        return self.patch(request, pk)

    def put(self, request, pk):
        return self.patch(request, pk)

    def delete(self, request, pk):
        """Reset candidate status back to Pending."""
        if not _has_perm(request.user, 'recruitment.edit'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        try:
            candidate = Candidate.objects.select_related('branch').get(pk=pk)
        except Candidate.DoesNotExist:
            return error('Candidate not found.', http_status=status.HTTP_404_NOT_FOUND)
        if not _can_access_candidate(request.user, candidate):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        if candidate.status == Candidate.STATUS_CONVERTED:
            return error('Cannot reset status of a converted candidate.')
        if candidate.status == Candidate.STATUS_PENDING:
            return success('Status is already Pending.', data=CandidateListSerializer(candidate).data)
        old_status = candidate.status
        candidate.status = Candidate.STATUS_PENDING
        candidate.save(update_fields=['status', 'updated_at'])
        CandidateLog.objects.create(
            candidate=candidate,
            log_type=CandidateLog.TYPE_INFO,
            title='Status reset to Pending',
            description=f'Reset from {old_status.replace("_", " ").title()} '
                        f'by {request.user.full_name or request.user.email}',
        )
        AuditLog.objects.create(
            user=request.user, action='candidate_status_reset', module='recruitment',
            object_id=str(candidate.pk),
            changes={'from': old_status, 'to': Candidate.STATUS_PENDING},
            branch=candidate.branch.branch_name if candidate.branch else '',
            ip_address=get_client_ip(request),
        )
        return success(f'{candidate.name} status reset to Pending.',
                       data=CandidateListSerializer(candidate).data)


# ─── HR Decision (Candidate Review) ──────────────────────────────────────────

class CandidateHRDecisionView(APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request, pk):
        if not _has_perm(request.user, 'recruitment.approve'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)

        try:
            candidate = Candidate.objects.get(pk=pk, status=Candidate.STATUS_SELECTED)
        except Candidate.DoesNotExist:
            return error('Candidate not found or not selected.', http_status=status.HTTP_404_NOT_FOUND)
        if not _can_access_candidate(request.user, candidate):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)

        decision = request.data.get('decision')
        if decision not in {'approve', 'reject'}:
            return error('decision must be "approve" or "reject".')

        remarks    = request.data.get('remarks', '')
        actor_name = request.user.full_name or request.user.email

        if decision == 'approve':
            # Template selection: default to welcome_employee if not specified
            template_name = (request.data.get('template_name') or 'welcome_employee').strip()

            # Sanitize extra_context: only string-keyed, identifier-named entries
            raw_extra = request.data.get('extra_context') or {}
            extra_context = {}
            if isinstance(raw_extra, dict):
                for k, v in raw_extra.items():
                    if isinstance(k, str) and k.isidentifier() and len(k) <= 100:
                        extra_context[k] = str(v)[:2000]

            candidate.hr_approved = True
            candidate.save(update_fields=['hr_approved', 'updated_at'])
            CandidateLog.objects.create(
                candidate=candidate,
                log_type=CandidateLog.TYPE_SUCCESS,
                title='HR Approved — Onboarded as Employee',
                description=f'Approved by {actor_name}. {remarks}'.strip('. '),
            )
            email_status = _send_candidate_email(candidate, template_name, request.user, extra_context)
            CandidateLog.objects.create(
                candidate=candidate,
                log_type=(CandidateLog.TYPE_SUCCESS
                          if email_status == CandidateEmail.STATUS_SENT
                          else CandidateLog.TYPE_WARN),
                title=('Onboarding email sent'
                       if email_status == CandidateEmail.STATUS_SENT
                       else 'Onboarding email failed — check SMTP settings'),
                description=f'Using template: {template_name}',
            )

            # Auto-assign default assessments so candidate must complete them
            # before accessing the employment portal
            if candidate.portal_user_id:
                from apps.assessments.models import Assessment, AssessmentItem, CandidateAssignment
                from apps.accounts.models import User as _User
                default_assessments = list(
                    Assessment.objects.filter(is_active=True, is_default=True).prefetch_related('items')
                )
                assigned_assessments = []
                for assessment in default_assessments:
                    max_score = assessment.items.filter(item_type=AssessmentItem.TYPE_QUIZ).count()
                    _, created = CandidateAssignment.objects.get_or_create(
                        candidate=candidate,
                        assessment=assessment,
                        defaults={'assigned_by': request.user, 'max_score': max_score},
                    )
                    if created:
                        assigned_assessments.append(assessment)

                if assigned_assessments:
                    portal_user = candidate.portal_user
                    portal_user.assessment_status = _User.ASSESSMENT_PENDING
                    portal_user.save(update_fields=['assessment_status', 'updated_at'])

                    company      = Company.objects.first()
                    company_name = company.company_name if company else ''
                    portal_url   = onboarding_portal_url(company)
                    for assessment in assigned_assessments:
                        try:
                            send_template_email(
                                recipient_email=candidate.email,
                                template_name='assessment_assigned',
                                context={
                                    'candidate_name':   candidate.name,
                                    'assessment_title': assessment.title,
                                    'company_name':     company_name,
                                    'portal_url':       portal_url,
                                },
                            )
                        except Exception:
                            logger.exception(
                                'Failed to send assessment_assigned email for "%s" to %s',
                                assessment.title, candidate.email,
                            )

            msg = f'{candidate.name} approved and onboarded!'
        else:
            CandidateLog.objects.create(
                candidate=candidate,
                log_type=CandidateLog.TYPE_WARN,
                title='HR requested revision',
                description=f'Remarks: {remarks or "Please recheck documents"}',
            )
            msg = 'Revision requested. Candidate notified.'

        AuditLog.objects.create(
            user=request.user, action=f'candidate_hr_{decision}d', module='recruitment',
            object_id=str(candidate.pk),
            changes={'name': candidate.name, 'decision': decision},
            branch=candidate.branch.branch_name if candidate.branch else '',
            ip_address=get_client_ip(request),
        )

        return success(msg, data=CandidateDetailSerializer(candidate).data)

    def get(self, request, pk):
        if not _has_perm(request.user, 'recruitment.view'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        try:
            candidate = Candidate.objects.select_related('branch').get(pk=pk)
        except Candidate.DoesNotExist:
            return error('Candidate not found.', http_status=status.HTTP_404_NOT_FOUND)
        if not _can_access_candidate(request.user, candidate):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        return success('HR decision status retrieved.', data={
            'id':          candidate.pk,
            'name':        candidate.name,
            'status':      candidate.status,
            'hr_approved': candidate.hr_approved,
            'updated_at':  candidate.updated_at,
        })

    def post(self, request, pk):
        return self.patch(request, pk)

    def put(self, request, pk):
        return self.patch(request, pk)

    def delete(self, request, pk):
        """Reset HR approval — sets hr_approved back to False."""
        if not _has_perm(request.user, 'recruitment.approve'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        try:
            candidate = Candidate.objects.select_related('branch').get(pk=pk)
        except Candidate.DoesNotExist:
            return error('Candidate not found.', http_status=status.HTTP_404_NOT_FOUND)
        if not _can_access_candidate(request.user, candidate):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        if not candidate.hr_approved:
            return success('HR decision has not been set — nothing to reset.',
                           data={'hr_approved': False})
        candidate.hr_approved = False
        candidate.save(update_fields=['hr_approved', 'updated_at'])
        CandidateLog.objects.create(
            candidate=candidate,
            log_type=CandidateLog.TYPE_WARN,
            title='HR approval reset',
            description=f'Reset by {request.user.full_name or request.user.email}',
        )
        AuditLog.objects.create(
            user=request.user, action='candidate_hr_decision_reset', module='recruitment',
            object_id=str(candidate.pk),
            changes={'hr_approved': False},
            branch=candidate.branch.branch_name if candidate.branch else '',
            ip_address=get_client_ip(request),
        )
        logger.info('HR approval reset for candidate %s by %s', pk, request.user.email)
        return success('HR approval reset.', data=CandidateDetailSerializer(candidate).data)


# ─── Candidate Review list (selected only, with logs) ─────────────────────────

class CandidateReviewListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _has_perm(request.user, 'recruitment.view'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)

        qs = (Candidate.objects
              .filter(_candidate_scope_q(request.user), status=Candidate.STATUS_SELECTED)
              .select_related('interviewer', 'added_by')
              .prefetch_related('logs')
              .order_by('-updated_at'))

        try:
            page_num  = max(1, int(request.query_params.get('page', 1)))
            page_size = min(50, max(1, int(request.query_params.get('page_size', 10))))
        except (ValueError, TypeError):
            page_num, page_size = 1, 10

        paginator = Paginator(qs, page_size)
        page_obj  = paginator.get_page(page_num)

        return success('Selected candidates retrieved.', data={
            'count':       paginator.count,
            'page':        page_obj.number,
            'page_size':   page_size,
            'total_pages': paginator.num_pages,
            'results':     CandidateDetailSerializer(page_obj.object_list, many=True).data,
        })

    def post(self, request):
        return self.get(request)

    def put(self, request):
        return error(
            f'PUT is not supported on {request.path}. '
            'Use PATCH /candidates/<id>/hr-decision/ to submit an HR decision.',
            http_status=status.HTTP_405_METHOD_NOT_ALLOWED,
        )

    def patch(self, request):
        return self.put(request)

    def delete(self, request):
        return error(
            f'DELETE is not supported on {request.path}. '
            'Use DELETE /candidates/<id>/hr-decision/ to reset a specific candidate\'s HR decision.',
            http_status=status.HTTP_405_METHOD_NOT_ALLOWED,
        )


# ─── Email Logs ────────────────────────────────────────────────────────────────

class CandidateEmailLogView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _has_perm(request.user, 'recruitment.view'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)

        qs = (CandidateEmail.objects
              .select_related('candidate', 'sent_by')
              .filter(_candidate_scope_q(request.user, 'candidate__'))
              .order_by('-sent_at'))

        if q := request.query_params.get('search'):
            if len(q) > 100:
                return error('search must be 100 characters or fewer.')
            qs = qs.filter(candidate__name__icontains=q) | qs.filter(to_email__icontains=q)

        try:
            page_num  = max(1, int(request.query_params.get('page', 1)))
            page_size = min(50, max(1, int(request.query_params.get('page_size', 20))))
        except (ValueError, TypeError):
            page_num, page_size = 1, 20

        paginator = Paginator(qs, page_size)
        page_obj  = paginator.get_page(page_num)

        return success('Email logs retrieved.', data={
            'count':       paginator.count,
            'page':        page_obj.number,
            'page_size':   page_size,
            'total_pages': paginator.num_pages,
            'results':     CandidateEmailSerializer(page_obj.object_list, many=True).data,
        })

    def post(self, request):
        return self.get(request)

    def put(self, request):
        return error(
            f'PUT is not supported on {request.path}. Email logs are read-only records.',
            http_status=status.HTTP_405_METHOD_NOT_ALLOWED,
        )

    def patch(self, request):
        return self.put(request)

    def delete(self, request):
        return error(
            f'DELETE is not supported on {request.path}. Email logs are permanent audit records.',
            http_status=status.HTTP_405_METHOD_NOT_ALLOWED,
        )


# ─── Manual Email Send ─────────────────────────────────────────────────────────

class SendCandidateEmailView(APIView):
    """
    POST /candidates/<pk>/send-email/
    HR manually sends any active email template to a specific candidate.

    Body:
        template_name  (str, required) — name of an active EmailTemplate
        extra_context  (dict, optional) — additional variables to merge into the template
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        if not _has_perm(request.user, 'recruitment.edit'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)

        template_name = request.data.get('template_name', '').strip()
        if not template_name:
            return error('template_name is required.')
        if len(template_name) > 100:
            return error('template_name must be 100 characters or fewer.')

        extra_context = request.data.get('extra_context', {})
        if not isinstance(extra_context, dict):
            return error('extra_context must be an object.')

        # Resolve recipient — Candidate (recruited) or User (direct hire)
        candidate   = None
        direct_user = None

        if str(pk).isdigit():
            try:
                candidate = Candidate.objects.select_related('branch', 'referral_by').get(id=int(pk))
            except Candidate.DoesNotExist:
                return error('Candidate not found.', http_status=status.HTTP_404_NOT_FOUND)
        else:
            # Try recruited path: Candidate linked to a portal user with this employee_id
            candidate = (
                Candidate.objects
                .select_related('branch', 'referral_by')
                .filter(portal_user__employee_id=pk)
                .first()
            )
            if not candidate:
                # Fallback: direct-hire employee — look up User directly
                try:
                    direct_user = User.objects.select_related('role').get(employee_id=pk)
                except User.DoesNotExist:
                    return error(
                        f'No candidate or employee found with ID "{pk}".',
                        http_status=status.HTTP_404_NOT_FOUND,
                    )

        # Same branch rule as every other candidate action (Branch Admins: own branch only).
        if candidate is not None and not _can_access_candidate(request.user, candidate):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        if direct_user is not None and not _has_perm(request.user, 'settings.edit'):
            caller_branch = (getattr(request.user, 'branch', '') or '').strip().lower()
            if caller_branch and (direct_user.branch or '').strip().lower() != caller_branch:
                return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)

        company      = Company.objects.first()
        company_name = company.company_name if company else ''

        if candidate:
            recipient_email = candidate.email
            context = {
                'candidate_name':         candidate.name,
                'position_applied':       candidate.position_applied,
                'company_name':           company_name,
                'branch_name':            candidate.branch.branch_name if candidate.branch else '',
                'interview_date':         (
                    candidate.interview_date.strftime('%d %b %Y')
                    if candidate.interview_date else ''
                ),
                'interview_mode_display': candidate.get_interview_mode_display(),
                'status_display':         candidate.get_status_display(),
                'referrer_name':          (
                    (direct_ref := candidate.referral_by) and
                    (direct_ref.full_name or direct_ref.email) or ''
                ),
            }
        else:
            # Direct-hire employee — build context from User model
            recipient_email = direct_user.email
            context = {
                'candidate_name':         direct_user.full_name or direct_user.email,
                'position_applied':       direct_user.designation or '',
                'company_name':           company_name,
                'branch_name':            direct_user.branch or '',
                'interview_date':         '',
                'interview_mode_display': '',
                'status_display':         '',
                'referrer_name':          '',
            }

        context.update(extra_context)

        sent_status = CandidateEmail.STATUS_FAILED
        try:
            send_template_email(
                recipient_email=recipient_email,
                template_name=template_name,
                context=context,
            )
            sent_status = CandidateEmail.STATUS_SENT
            logger.info(
                'Manual email "%s" sent to %s by %s',
                template_name, recipient_email, request.user.email,
            )
        except LookupError as exc:
            return error(str(exc), http_status=status.HTTP_404_NOT_FOUND)
        except smtplib.SMTPResponseException as exc:
            logger.exception(
                'Manual email "%s" failed for pk=%s', template_name, pk,
            )
            # 550/452-style responses from the provider mean the sending
            # account hit its own rate/quota limit — a transient capacity
            # issue, not a config problem. Surfacing it distinctly stops HR
            # from chasing SMTP settings that are actually fine.
            if exc.smtp_code in (450, 451, 452, 550) and b'limit' in exc.smtp_error.lower():
                return error(
                    'The sending mailbox has hit its daily email limit. '
                    'Try again later or contact your administrator.'
                )
            return error('Failed to send email. Check SMTP configuration.')
        except Exception:
            logger.exception(
                'Manual email "%s" failed for pk=%s', template_name, pk,
            )
            return error('Failed to send email. Check SMTP configuration.')
        finally:
            if candidate:
                CandidateEmail.objects.create(
                    candidate=candidate,
                    template_used=template_name,
                    subject=template_name,
                    to_email=recipient_email,
                    status=sent_status,
                    sent_by=request.user,
                )

        AuditLog.objects.create(
            user=request.user,
            action='manual_email_sent',
            module='recruitment',
            object_id=str(candidate.pk) if candidate else str(pk),
            changes={'template_name': template_name, 'recipient': recipient_email},
            branch=(candidate.branch.branch_name if candidate and candidate.branch else ''),
            ip_address=get_client_ip(request),
        )
        return success(f'Email sent to {recipient_email}.')


# ─── Stats ─────────────────────────────────────────────────────────────────────

class CandidateStatsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _has_perm(request.user, 'recruitment.view'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)

        scoped   = Candidate.objects.filter(_candidate_scope_q(request.user))
        total    = scoped.count()
        pending  = scoped.filter(status=Candidate.STATUS_PENDING).count()
        selected = scoped.filter(status=Candidate.STATUS_SELECTED).count()
        rejected = scoped.filter(status=Candidate.STATUS_REJECTED).count()
        pending_review = scoped.filter(
            status=Candidate.STATUS_SELECTED, details_filled=True, hr_approved=False
        ).count()

        return success('Recruitment stats retrieved.', data={
            'total': total, 'pending': pending,
            'selected': selected, 'rejected': rejected,
            'pending_review': pending_review,
        })

    def post(self, request):
        return self.get(request)

    def put(self, request):
        return error(
            f'PUT is not supported on {request.path}. Stats are computed — no data to update.',
            http_status=status.HTTP_405_METHOD_NOT_ALLOWED,
        )

    def patch(self, request):
        return self.put(request)

    def delete(self, request):
        return error(
            f'DELETE is not supported on {request.path}. Stats are computed — no data to delete.',
            http_status=status.HTTP_405_METHOD_NOT_ALLOWED,
        )


# ─── Portal helpers ────────────────────────────────────────────────────────────

def _portal_login_status(candidate):
    return {
        'id':                      candidate.pk,
        'name':                    candidate.name,
        'email':                   candidate.email,
        'portal_credentials_sent': candidate.portal_credentials_sent,
        'has_portal_account':      candidate.portal_user_id is not None,
        'candidate_status':        candidate.status,
    }


def _revoke_portal_access(request, pk):
    """Deactivate portal user account and clear credentials flag on candidate."""
    if not _has_perm(request.user, 'recruitment.edit'):
        return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
    try:
        with transaction.atomic():
            candidate = Candidate.objects.select_for_update().get(pk=pk)
            if not _can_access_candidate(request.user, candidate):
                return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
            if not candidate.portal_credentials_sent or not candidate.portal_user_id:
                return error(
                    'No active portal account found for this candidate.',
                    http_status=status.HTTP_400_BAD_REQUEST,
                )
            portal_user = candidate.portal_user
            if portal_user and (portal_user.employee_id
                                or portal_user.onboarding_status == User.ONBOARDING_COMPLETE
                                or candidate.status == Candidate.STATUS_CONVERTED):
                # This login is now an employee account; never deactivate it from recruitment.
                return error('This candidate has already become an employee, so their login cannot be '
                             'revoked here. Manage the account from Employee Management.')
            if portal_user:
                portal_user.is_active = False
                portal_user.save(update_fields=['is_active', 'updated_at'])
            candidate.portal_credentials_sent = False
            candidate.save(update_fields=['portal_credentials_sent', 'updated_at'])
            CandidateLog.objects.create(
                candidate=candidate,
                log_type=CandidateLog.TYPE_WARN,
                title='Portal access revoked',
                description=f'Revoked by {request.user.full_name or request.user.email}',
            )
            AuditLog.objects.create(
                user=request.user, action='portal_access_revoked', module='recruitment',
                object_id=str(candidate.pk),
                changes={'email': candidate.email},
                branch=candidate.branch.branch_name if candidate.branch else '',
                ip_address=get_client_ip(request),
            )
    except Candidate.DoesNotExist:
        return error('Candidate not found.', http_status=status.HTTP_404_NOT_FOUND)
    except Exception as exc:
        logger.error('_revoke_portal_access failed pk=%s: %s', pk, exc, exc_info=True)
        return error('Failed to revoke portal access. Please try again.',
                     http_status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    logger.info('Portal access revoked for candidate %s by %s', pk, request.user.email)
    return success('Portal access revoked successfully.')


# ─── Send Portal Login (candidate onboarding invite) ──────────────────────────

class _PortalEmailFailed(Exception):
    """Raised inside the account transaction so a failed invite email rolls it back."""
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def _temp_password() -> str:
    alphabet = string.ascii_letters + string.digits
    return ''.join(secrets.choice(alphabet) for _ in range(12))


def _send_portal_invite(candidate, company_name: str, temp_password: str, portal_url: str) -> None:
    try:
        send_template_email(
            recipient_email=candidate.email,
            template_name='portal_invite',
            context={
                'candidate_name': candidate.name,
                'position':       candidate.position_applied,
                'company_name':   company_name,
                'company_code':   get_current_company_code(),
                'login_email':    candidate.email,
                'temp_password':  temp_password,
                'portal_url':     portal_url,
            },
        )
    except (LookupError, RuntimeError) as exc:       # our own messages: missing template / no SMTP
        logger.warning('Portal invite to candidate %s not sent: %s', candidate.pk, exc)
        raise _PortalEmailFailed(f'{exc}') from exc
    except Exception as exc:
        logger.exception('Failed to send portal invite to candidate %s: %s', candidate.pk, exc)
        raise _PortalEmailFailed('Check the email (SMTP) settings.') from exc


def _log_portal_email(candidate, request, *, sent: bool, resent: bool, company_name: str) -> None:
    CandidateEmail.objects.create(
        candidate=candidate,
        template_used='portal_invite',
        subject=f'Your Portal Login{" (Resent)" if resent else ""} — {company_name}',
        to_email=candidate.email,
        status=CandidateEmail.STATUS_SENT if sent else CandidateEmail.STATUS_FAILED,
        sent_by=request.user,
    )
    what = 'Portal credentials resent' if resent else 'Portal invite email sent'
    CandidateLog.objects.create(
        candidate=candidate,
        log_type=CandidateLog.TYPE_SUCCESS if sent else CandidateLog.TYPE_WARN,
        title=what if sent else f'{what.replace(" sent", "").replace(" resent", " resend")} failed — nothing changed',
        description=f'To: {candidate.email}. By {request.user.full_name or request.user.email}.',
    )


def _portal_email_conflict(candidate, existing):
    """Why Send Login can't create an account for this email — never creates a duplicate."""
    if existing.pk == candidate.portal_user_id:
        return error(
            'This candidate already has a portal account. Use Resend Login to issue new credentials '
            '(their onboarding progress is kept).',
            data={'resend_available': True}, http_status=status.HTTP_409_CONFLICT,
        )
    if existing.employee_id or existing.onboarding_status == User.ONBOARDING_COMPLETE or existing.role_id:
        ref = f' (Employee ID {existing.employee_id})' if existing.employee_id else ''
        return error(
            f'This email address belongs to an existing employee account{ref}. '
            'A candidate portal login cannot be created for it.',
            http_status=status.HTTP_409_CONFLICT,
        )
    other = Candidate.objects.filter(portal_user=existing).exclude(pk=candidate.pk).first()
    if other is not None:
        return error(
            f'This email address is already used by the portal login of another candidate ({other.name}).',
            http_status=status.HTTP_409_CONFLICT,
        )
    return error(
        'A user account already exists for this email address. Contact an administrator.',
        http_status=status.HTTP_409_CONFLICT,
    )


class SendPortalLoginView(APIView):
    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def post(self, request, pk):
        if not _has_perm(request.user, 'recruitment.edit'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)

        try:
            candidate = Candidate.objects.select_for_update(of=('self',)).select_related('branch').get(pk=pk)
        except Candidate.DoesNotExist:
            return error('Candidate not found.', http_status=status.HTTP_404_NOT_FOUND)
        if not _can_access_candidate(request.user, candidate):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)

        if candidate.status != Candidate.STATUS_SELECTED:
            return error('Send Login is available only for Selected candidates.')

        if candidate.portal_credentials_sent and candidate.portal_user_id:
            return error('Portal login already sent. Use Resend Login to issue new credentials.',
                         data={'resend_available': True})

        if not candidate.email or not candidate.email.strip():
            return error('Candidate does not have a valid email address.')

        existing = User.objects.filter(email__iexact=candidate.email).first()
        if existing is not None:
            return _portal_email_conflict(candidate, existing)

        portal_url_override = (request.data.get('portal_url') or '').strip()
        if portal_url_override and not portal_url_override.startswith(('http://', 'https://')):
            return error('portal_url must start with http:// or https://.')

        company      = Company.objects.first()
        company_name = company.company_name if company else ''
        portal_url   = portal_url_override or onboarding_portal_url(company)
        if not portal_url:
            return error(_PORTAL_LINK_MISSING)

        temp_password = _temp_password()
        try:
            # The account, the candidate's new status and the email succeed or fail together:
            # if the email can't be sent nothing is created, so Send Login can simply be retried.
            with transaction.atomic():
                portal_user = User.objects.create_user(
                    email            = candidate.email,
                    password         = temp_password,
                    full_name        = candidate.name,
                    must_change_password = True,
                    onboarding_status    = User.ONBOARDING_PENDING,
                )
                # Assessments are assigned after HR approval, not at portal login.
                # Set complete so the candidate goes straight to the onboarding wizard.
                portal_user.assessment_status = User.ASSESSMENT_COMPLETE
                portal_user.save(update_fields=['assessment_status', 'updated_at'])

                candidate.portal_user             = portal_user
                candidate.portal_credentials_sent = True
                candidate.status                  = Candidate.STATUS_OFFER_SENT
                candidate.save(update_fields=['portal_user', 'portal_credentials_sent', 'status', 'updated_at'])

                _send_portal_invite(candidate, company_name, temp_password, portal_url)
        except _PortalEmailFailed as exc:
            candidate.refresh_from_db()
            _log_portal_email(candidate, request, sent=False, resent=False, company_name=company_name)
            return error(
                f'The login email could not be sent, so no portal account was created. {exc.reason} '
                'Fix the problem and use Send Login again.',
            )

        CandidateLog.objects.create(
            candidate=candidate,
            log_type=CandidateLog.TYPE_INFO,
            title='Portal login sent',
            description=f'Account created for {candidate.email}. Sent by {request.user.full_name or request.user.email}.',
        )
        _log_portal_email(candidate, request, sent=True, resent=False, company_name=company_name)
        AuditLog.objects.create(
            user=request.user, action='portal_login_sent', module='recruitment',
            object_id=str(candidate.pk),
            changes={'email': candidate.email},
            branch=candidate.branch.branch_name if candidate.branch else '',
            ip_address=get_client_ip(request),
        )
        return success('Portal login sent successfully.', data={'email': candidate.email})

    def get(self, request, pk):
        if not _has_perm(request.user, 'recruitment.view'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        try:
            candidate = Candidate.objects.select_related('branch').get(pk=pk)
        except Candidate.DoesNotExist:
            return error('Candidate not found.', http_status=status.HTTP_404_NOT_FOUND)
        if not _can_access_candidate(request.user, candidate):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        return success('Portal login status retrieved.', data=_portal_login_status(candidate))

    def put(self, request, pk):
        return self.post(request, pk)

    def patch(self, request, pk):
        return self.post(request, pk)

    def delete(self, request, pk):
        return _revoke_portal_access(request, pk)


# ─── Resend Portal Login ───────────────────────────────────────────────────────

class ResendPortalLoginView(APIView):
   
    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def post(self, request, pk):
        if not _has_perm(request.user, 'recruitment.edit'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)

        try:
            candidate = Candidate.objects.select_for_update(of=('self',)).select_related('branch', 'portal_user').get(pk=pk)
        except Candidate.DoesNotExist:
            return error('Candidate not found.', http_status=status.HTTP_404_NOT_FOUND)
        if not _can_access_candidate(request.user, candidate):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)

        portal_user = candidate.portal_user
        if portal_user is None:
            return error(
                'Portal login has not been sent yet. Use Send Login first.',
                http_status=status.HTTP_400_BAD_REQUEST,
            )
        if candidate.status not in (Candidate.STATUS_OFFER_SENT, Candidate.STATUS_SELECTED):
            return error('Login can only be resent while the candidate is Selected or Offer Sent.')
        if portal_user.onboarding_status == User.ONBOARDING_COMPLETE or portal_user.employee_id:
            return error('This candidate has already completed onboarding and cannot receive new credentials.')

        # Validate everything BEFORE touching the password.
        portal_url_override = (request.data.get('portal_url') or '').strip()
        if portal_url_override and not portal_url_override.startswith(('http://', 'https://')):
            return error('portal_url must start with http:// or https://.')

        company      = Company.objects.first()
        company_name = company.company_name if company else ''
        portal_url   = portal_url_override or onboarding_portal_url(company)
        if not portal_url:
            return error(_PORTAL_LINK_MISSING)
        restoring    = not portal_user.is_active or not candidate.portal_credentials_sent

        temp_password = _temp_password()
        try:
            # New password (and, for a revoked login, re-activation) only takes effect if the
            # email is sent — otherwise the candidate's current password keeps working.
            # Onboarding progress (onboarding_status, saved details) is never touched.
            with transaction.atomic():
                portal_user.set_password(temp_password)
                portal_user.must_change_password = True
                portal_user.is_active = True
                portal_user.save(update_fields=['password', 'must_change_password', 'is_active'])
                updates = []
                if not candidate.portal_credentials_sent:
                    candidate.portal_credentials_sent = True
                    updates.append('portal_credentials_sent')
                if candidate.status == Candidate.STATUS_SELECTED:
                    candidate.status = Candidate.STATUS_OFFER_SENT
                    updates.append('status')
                if updates:
                    candidate.save(update_fields=updates + ['updated_at'])
                _send_portal_invite(candidate, company_name, temp_password, portal_url)
        except _PortalEmailFailed as exc:
            candidate.refresh_from_db()
            _log_portal_email(candidate, request, sent=False, resent=True, company_name=company_name)
            return error(
                f'The login email could not be sent. {exc.reason} '
                "Nothing was changed — the candidate's current password still works. Try again after fixing it.",
            )

        _log_portal_email(candidate, request, sent=True, resent=True, company_name=company_name)
        if restoring:
            CandidateLog.objects.create(
                candidate=candidate, log_type=CandidateLog.TYPE_INFO, title='Portal access restored',
                description=f'Restored by {request.user.full_name or request.user.email}.',
            )
        AuditLog.objects.create(
            user=request.user, action='portal_access_restored' if restoring else 'portal_login_resent',
            module='recruitment',
            object_id=str(candidate.pk),
            changes={'email': candidate.email},
            branch=candidate.branch.branch_name if candidate.branch else '',
            ip_address=get_client_ip(request),
        )
        return success('Portal credentials resent successfully.', data={'email': candidate.email})

    def get(self, request, pk):
        if not _has_perm(request.user, 'recruitment.view'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        try:
            candidate = Candidate.objects.select_related('branch').get(pk=pk)
        except Candidate.DoesNotExist:
            return error('Candidate not found.', http_status=status.HTTP_404_NOT_FOUND)
        if not _can_access_candidate(request.user, candidate):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        return success('Portal login status retrieved.', data=_portal_login_status(candidate))

    def put(self, request, pk):
        return self.post(request, pk)

    def patch(self, request, pk):
        return self.post(request, pk)

    def delete(self, request, pk):
        return _revoke_portal_access(request, pk)



# ─── Interview rounds and reapplication ───────────────────────────────────────

def _locked_candidate(request, pk, perm='recruitment.edit'):
    """(candidate, None) locked for update, or (None, error response). Same gates as editing."""
    if not _has_perm(request.user, perm):
        return None, error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
    try:
        qs = Candidate.objects.select_related('branch')
        if perm == 'recruitment.edit':
            qs = qs.select_for_update(of=('self',))
        candidate = qs.get(pk=pk)
    except Candidate.DoesNotExist:
        return None, error('Candidate not found.', http_status=status.HTTP_404_NOT_FOUND)
    if not _can_access_candidate(request.user, candidate):
        return None, error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
    return candidate, None


def _actor(request):
    return request.user.full_name or request.user.email


class CandidateInterviewRoundsView(APIView):
    """
    GET  — every interview round of the candidate (Interview History).
    POST — Schedule Next Interview: only after Interview Done. Closes the current round with
           the outcome HR records, starts the next round on the same candidate (no new
           candidate, account or onboarding record) and sends the usual invitation once.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        candidate, err = _locked_candidate(request, pk, perm='recruitment.view')
        if err:
            return err
        rounds = candidate.interviews.select_related('interviewer', 'created_by')
        return success('Interview rounds.', data=CandidateInterviewSerializer(rounds, many=True).data)

    @transaction.atomic
    def post(self, request, pk):
        candidate, err = _locked_candidate(request, pk)
        if err:
            return err
        if candidate.status != Candidate.STATUS_INTERVIEW_DONE:
            return error('The next interview can be scheduled once the current one is marked Interview Done.')

        schedule = CandidateNextRoundSerializer(data=request.data)
        if not schedule.is_valid():
            return error(first_error(schedule.errors), data=schedule.errors,
                         http_status=status.HTTP_422_UNPROCESSABLE_ENTITY)
        outcome = CandidateInterviewOutcomeSerializer(data={
            k: request.data[f'previous_{k}'] for k in ('result', 'feedback', 'remarks')
            if f'previous_{k}' in request.data
        })
        if not outcome.is_valid():
            return error(first_error(outcome.errors), data=outcome.errors,
                         http_status=status.HTTP_422_UNPROCESSABLE_ENTITY)

        previous = _sync_current_round(candidate, request.user)
        if previous is not None:
            for field, value in outcome.validated_data.items():
                setattr(previous, field, value)
            previous.is_closed = True
            previous.save()

        v = schedule.validated_data
        mode = v.get('interview_mode') or candidate.interview_mode or Candidate.MODE_IN_PERSON
        candidate.interview_date = v['interview_date']
        candidate.interview_time = v.get('interview_time')
        candidate.interviewer    = v.get('interviewer')
        candidate.interview_mode = mode
        candidate.meeting_link   = (v.get('meeting_link') or '') if mode == Candidate.MODE_VIDEO_CALL else ''
        candidate.status         = Candidate.STATUS_INTERVIEW_SCHEDULED
        candidate.save(update_fields=['interview_date', 'interview_time', 'interviewer', 'interview_mode',
                                      'meeting_link', 'status', 'updated_at'])
        new_round = _sync_current_round(candidate, request.user)

        prev_text = ''
        if previous is not None:
            prev_text = f'Round {previous.round_no} closed ({previous.get_result_display()}). '
        CandidateLog.objects.create(
            candidate=candidate, log_type=CandidateLog.TYPE_INFO,
            title=f'Round {new_round.round_no} interview scheduled',
            description=(f'{prev_text}Round {new_round.round_no}: '
                         f'{_fmt_schedule(candidate.interview_date, candidate.interview_time)}. By {_actor(request)}.'),
        )
        AuditLog.objects.create(
            user=request.user, action='candidate_next_interview', module='recruitment',
            object_id=str(candidate.pk),
            changes={'round': new_round.round_no, 'interview_date': str(candidate.interview_date),
                     'interview_time': str(candidate.interview_time or ''),
                     'previous_result': previous.result if previous else None},
            branch=candidate.branch.branch_name if candidate.branch else '',
            ip_address=get_client_ip(request),
        )
        # A new round always notifies (the old values belong to the previous round).
        _fire_interview_date_emails_if_needed(candidate)
        return success(f'Round {new_round.round_no} interview scheduled.',
                       data=CandidateDetailSerializer(candidate).data)


class CandidateInterviewRoundDetailView(APIView):
    """PATCH — record the result, feedback and remarks of one round."""
    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def patch(self, request, pk, round_id):
        candidate, err = _locked_candidate(request, pk)
        if err:
            return err
        if candidate.status == Candidate.STATUS_CONVERTED:
            return error('Cannot edit a candidate who has already been converted to an employee.')
        try:
            rnd = candidate.interviews.get(pk=round_id)
        except CandidateInterview.DoesNotExist:
            return error('Interview round not found.', http_status=status.HTTP_404_NOT_FOUND)
        outcome = CandidateInterviewOutcomeSerializer(data=request.data)
        if not outcome.is_valid():
            return error(first_error(outcome.errors), data=outcome.errors,
                         http_status=status.HTTP_422_UNPROCESSABLE_ENTITY)
        if not outcome.validated_data:
            return error('Nothing to update.')
        for field, value in outcome.validated_data.items():
            setattr(rnd, field, value)
        rnd.save()
        CandidateLog.objects.create(
            candidate=candidate, log_type=CandidateLog.TYPE_INFO,
            title=f'Round {rnd.round_no} outcome recorded',
            description=f'Result: {rnd.get_result_display()}. By {_actor(request)}.',
        )
        return success('Interview round updated.', data=CandidateInterviewSerializer(rnd).data)


class CandidateReopenView(APIView):
    """
    POST — Reopen / Reapply a rejected candidate on the same record: earlier rounds are kept
    (closed), the previous application and rejection are written to the activity log, and the
    candidate starts again at Pending with no interview scheduled. Not available once a portal
    login exists, so a candidate can never get a second account or onboarding record.
    """
    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def post(self, request, pk):
        candidate, err = _locked_candidate(request, pk)
        if err:
            return err
        if candidate.status != Candidate.STATUS_REJECTED:
            return error('Only rejected candidates can be reopened.')
        if candidate.portal_user_id or candidate.portal_credentials_sent:
            return error('This candidate already has a portal login, so the application cannot be reopened.')

        data, branch_err = _scoped_candidate_branch(request, required=False)
        if branch_err:
            return branch_err
        changes = {'position_applied': data.get('position_applied') or candidate.position_applied}
        if 'branch' in data:
            changes['branch'] = data.get('branch')
        ser = CandidateUpdateSerializer(candidate, data=changes, partial=True)
        if not ser.is_valid():
            return error(first_error(ser.errors), data=ser.errors,
                         http_status=status.HTTP_422_UNPROCESSABLE_ENTITY)
        remarks = (request.data.get('remarks') or '').strip()
        if len(remarks) > 2000:
            return error('Remarks must be 2000 characters or fewer.')

        _sync_current_round(candidate, request.user)
        candidate.interviews.filter(is_closed=False).update(is_closed=True, updated_at=timezone.now())

        # Normally already sent on Reject; the cancellation task never sends one twice.
        _queue_interview_cancellation(candidate)

        prev_position = candidate.position_applied
        prev_branch   = candidate.branch.branch_name if candidate.branch else 'no branch'
        new_branch    = ser.validated_data.get('branch', candidate.branch)
        candidate.position_applied = ser.validated_data['position_applied']
        candidate.branch           = new_branch
        candidate.status           = Candidate.STATUS_PENDING
        candidate.interview_date   = None
        candidate.interview_time   = None
        candidate.interviewer      = None
        candidate.meeting_link     = ''
        candidate.save(update_fields=['position_applied', 'branch', 'status', 'interview_date',
                                      'interview_time', 'interviewer', 'meeting_link', 'updated_at'])

        new_branch_name = new_branch.branch_name if new_branch else 'no branch'
        CandidateLog.objects.create(
            candidate=candidate, log_type=CandidateLog.TYPE_INFO, title='Application reopened',
            description=(f'Previous application: {prev_position} ({prev_branch}), Rejected. '
                         f'New application: {candidate.position_applied} ({new_branch_name}). '
                         f'By {_actor(request)}.' + (f' Remarks: {remarks}' if remarks else '')),
        )
        AuditLog.objects.create(
            user=request.user, action='candidate_reopened', module='recruitment',
            object_id=str(candidate.pk),
            changes={'from_position': prev_position, 'to_position': candidate.position_applied,
                     'from_branch': prev_branch, 'to_branch': new_branch_name, 'remarks': remarks},
            branch=new_branch_name if new_branch else '',
            ip_address=get_client_ip(request),
        )
        return success('Application reopened.', data=CandidateDetailSerializer(candidate).data)


# ─── Referrals ────────────────────────────────────────────────────────────────

class ReferralListCreateView(APIView):
   
    permission_classes = [IsAuthenticated]

    def get(self, request):
        queryset = (
            Candidate.objects
            .select_related('branch', 'interviewer', 'referral_by', 'added_by')
            .filter(referral_by=request.user)
        )
        page_obj, paginator = paginate(queryset, request, default_page_size=20)
        serializer = CandidateListSerializer(page_obj.object_list, many=True)
        return success('Referrals fetched.', paginated_data(paginator, page_obj, serializer.data))

    def post(self, request):
        
        serializer = ReferralSubmitSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors))
        candidate = serializer.save(
            referral_by=request.user,
            added_by=request.user,
            status=Candidate.STATUS_PENDING,
            source=Candidate.SOURCE_REFERRAL,
        )
        from django.db import connection
        from apps.recruitment.tasks import send_referral_submission_emails_task

        def _dispatch(candidate_id=candidate.pk, schema_name=connection.schema_name):
            try:
                # ignore_result=True — nothing here ever calls .get() on the
                # returned AsyncResult, but apply_async() still subscribes to
                # a Redis pub/sub channel for the result by default (so a
                # later .get() would work), and retries that subscription up
                # to 20 times against the *result backend* if Redis is
                # unreachable — a completely separate retry loop from the
                # broker-connection one that retry=False/CELERY_BROKER_*
                # below bound. ignore_result=True skips it entirely.
                # retry=False — a single, capped-timeout attempt (see
                # CELERY_BROKER_TRANSPORT_OPTIONS) so a down/unreachable
                # broker fails in ~1s instead of blocking this request for
                # up to 20s on Kombu's default connection retry loop.
                send_referral_submission_emails_task.apply_async(
                    args=[schema_name, candidate_id], retry=False, ignore_result=True,
                )
            except Exception as exc:
                logger.error(
                    'Failed to queue referral-submission email for candidate %s: %s',
                    candidate_id, exc, exc_info=True,
                )

        transaction.on_commit(_dispatch)
        logger.info('Referral submitted by %s for %s', request.user.email, candidate.email)
        return success(
            'Referral submitted successfully.',
            CandidateListSerializer(candidate).data,
            http_status=status.HTTP_201_CREATED,
        )


class ReferralAllView(APIView):
    
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _has_perm(request.user, 'recruitment.view'):
            return error('Permission denied.', http_status=status.HTTP_403_FORBIDDEN)

        _pipeline_statuses = [
            Candidate.STATUS_PENDING,
            Candidate.STATUS_SCREENING,
            Candidate.STATUS_INTERVIEW_SCHEDULED,
            Candidate.STATUS_INTERVIEW_DONE,
            Candidate.STATUS_OFFER_SENT,
        ]

        base_qs = Candidate.objects.filter(referral_by__isnull=False)

        stats = base_qs.aggregate(
            total_referred=Count('id'),
            in_pipeline=Count('id', filter=Q(status__in=_pipeline_statuses)),
            selected=Count('id', filter=Q(status=Candidate.STATUS_SELECTED)),
            converted=Count('id', filter=Q(status=Candidate.STATUS_CONVERTED)),
        )

        queryset = base_qs.select_related('branch', 'interviewer', 'referral_by', 'added_by')
        page_obj, paginator = paginate(queryset, request, default_page_size=20)
        serializer = CandidateListSerializer(page_obj.object_list, many=True)
        data = paginated_data(paginator, page_obj, serializer.data)
        data['stats'] = {
            'total_referred': stats['total_referred'],
            'in_pipeline':    stats['in_pipeline'],
            'selected':       stats['selected'],
            'converted':      stats['converted'],
        }
        return success('Referrals fetched.', data)


# ─── Referral Rules ───────────────────────────────────────────────────────────

class ReferralRuleListCreateView(APIView):
    
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _has_perm(request.user, 'settings.view'):
            return error('Permission denied.', http_status=status.HTTP_403_FORBIDDEN)
        rules = ReferralRule.objects.all()
        # default_page_size=100: the settings page renders this whole list
        # at once (order-ranked bonus tiers, not a growing transactional
        # table) with no pagination UI of its own — a bounded set, so this
        # keeps that page's existing "show everything" behavior intact
        # while still capping the endpoint like every other list view.
        page_obj, paginator = paginate(rules, request, default_page_size=100)
        return success(
            'Rules fetched.',
            paginated_data(paginator, page_obj, ReferralRuleSerializer(page_obj.object_list, many=True).data),
        )

    def post(self, request):
        if not can_edit_settings(request.user):
            return error('Permission denied.', http_status=status.HTTP_403_FORBIDDEN)
        serializer = ReferralRuleSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors))
        rule = serializer.save()
        logger.info('ReferralRule "%s" created by %s', rule.title, request.user.email)
        return success('Rule created.', ReferralRuleSerializer(rule).data, http_status=status.HTTP_201_CREATED)


class ReferralRuleDetailView(APIView):
   
    permission_classes = [IsAuthenticated]

    def _get_rule(self, pk):
        try:
            return ReferralRule.objects.get(pk=pk)
        except ReferralRule.DoesNotExist:
            return None

    def patch(self, request, pk):
        if not can_edit_settings(request.user):
            return error('Permission denied.', http_status=status.HTTP_403_FORBIDDEN)
        rule = self._get_rule(pk)
        if not rule:
            return error('Rule not found.', http_status=status.HTTP_404_NOT_FOUND)
        serializer = ReferralRuleSerializer(rule, data=request.data, partial=True)
        if not serializer.is_valid():
            return error(first_error(serializer.errors))
        serializer.save()
        logger.info('ReferralRule "%s" updated by %s', rule.title, request.user.email)
        return success('Rule updated.', ReferralRuleSerializer(rule).data)

    def delete(self, request, pk):
        if not _has_perm(request.user, 'settings.edit'):
            return error('Permission denied.', http_status=status.HTTP_403_FORBIDDEN)
        rule = self._get_rule(pk)
        if not rule:
            return error('Rule not found.', http_status=status.HTTP_404_NOT_FOUND)
        title = rule.title
        rule.delete()
        logger.info('ReferralRule "%s" deleted by %s', title, request.user.email)
        return success('Rule deleted.', None)


# ─── Referral Bonuses ──────────────────────────────────────────────────────────

class ReferralBonusListView(APIView):
   
    permission_classes = [IsAuthenticated]

    def get(self, request):
        scope = request.query_params.get('scope', '')
        has_approve = _has_perm(request.user, 'recruitment.edit')

        if scope == 'my' or not has_approve:
            qs = (
                ReferralBonus.objects
                .select_related('candidate', 'referrer', 'approved_by', 'paid_by')
                .filter(referrer=request.user)
            )
        else:
            qs = (
                ReferralBonus.objects
                .select_related('candidate', 'referrer', 'approved_by', 'paid_by')
                .all()
            )

        status_filter = request.query_params.get('status')
        if status_filter:
            qs = qs.filter(status=status_filter)

        page_obj, paginator = paginate(qs, request, default_page_size=20)
        serializer = ReferralBonusSerializer(page_obj.object_list, many=True)
        return success('Referral bonuses retrieved.', paginated_data(paginator, page_obj, serializer.data))


class ReferralBonusDetailView(APIView):
    
    permission_classes = [IsAuthenticated]

    def _get_bonus(self, pk):
        try:
            return ReferralBonus.objects.select_related(
                'candidate', 'referrer', 'approved_by', 'paid_by'
            ).get(pk=pk)
        except ReferralBonus.DoesNotExist:
            return None

    def get(self, request, pk):
        bonus = self._get_bonus(pk)
        if not bonus:
            return error('Referral bonus not found.', http_status=status.HTTP_404_NOT_FOUND)
        has_approve = _has_perm(request.user, 'recruitment.edit')
        if not has_approve and bonus.referrer_id != request.user.id:
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        return success('Referral bonus retrieved.', ReferralBonusSerializer(bonus).data)

    def patch(self, request, pk):
        if not _has_perm(request.user, 'recruitment.edit'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        bonus = self._get_bonus(pk)
        if not bonus:
            return error('Referral bonus not found.', http_status=status.HTTP_404_NOT_FOUND)
        if bonus.status == ReferralBonus.STATUS_PAID:
            return error('Cannot edit a bonus that has already been paid.')

        if 'bonus_amount' in request.data:
            try:
                amount = Decimal(str(request.data['bonus_amount']))
                if amount < 0:
                    raise ValueError
            except (TypeError, ValueError, InvalidOperation):
                return error('bonus_amount must be a non-negative number.')
            bonus.bonus_amount = amount

        if 'notes' in request.data:
            bonus.notes = str(request.data['notes']).strip()

        bonus.save(update_fields=['bonus_amount', 'notes', 'updated_at'])
        logger.info('Referral bonus %s updated by %s', pk, request.user.email)
        return success('Referral bonus updated.', ReferralBonusSerializer(bonus).data)

    def put(self, request, pk):
        return self.patch(request, pk)


class ReferralBonusApproveView(APIView):
   
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        from django.utils import timezone as tz
        if not _has_perm(request.user, 'recruitment.edit'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        try:
            bonus = ReferralBonus.objects.select_related('candidate', 'referrer').get(pk=pk)
        except ReferralBonus.DoesNotExist:
            return error('Referral bonus not found.', http_status=status.HTTP_404_NOT_FOUND)

        if bonus.status != ReferralBonus.STATUS_PENDING:
            return error(
                f'Bonus is already {bonus.get_status_display()}. Only pending bonuses can be approved.',
                http_status=status.HTTP_409_CONFLICT,
            )

        if 'bonus_amount' in request.data:
            try:
                amount = Decimal(str(request.data['bonus_amount']))
                if amount < 0:
                    raise ValueError
                bonus.bonus_amount = amount
            except (TypeError, ValueError, InvalidOperation):
                return error('bonus_amount must be a non-negative number.')

        if 'notes' in request.data:
            bonus.notes = str(request.data['notes']).strip()

        bonus.status      = ReferralBonus.STATUS_APPROVED
        bonus.approved_by = request.user
        bonus.approved_at = tz.now()
        bonus.save(update_fields=['bonus_amount', 'notes', 'status', 'approved_by', 'approved_at', 'updated_at'])

        AuditLog.objects.create(
            user=request.user, action='referral_bonus_approved', module='recruitment',
            object_id=str(bonus.pk),
            changes={'referrer': bonus.referrer.employee_id, 'amount': str(bonus.bonus_amount)},
            branch=bonus.referrer.branch,
            ip_address=get_client_ip(request),
        )
        logger.info('Referral bonus %s approved by %s (amount: %s)', pk, request.user.email, bonus.bonus_amount)
        return success(
            f'Bonus of ₹{bonus.bonus_amount} approved for {bonus.referrer.full_name}.',
            ReferralBonusSerializer(bonus).data,
        )


class ReferralBonusPayView(APIView):
    
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        from django.utils import timezone as tz
        if not _has_perm(request.user, 'recruitment.edit'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        try:
            bonus = ReferralBonus.objects.select_related('candidate', 'referrer').get(pk=pk)
        except ReferralBonus.DoesNotExist:
            return error('Referral bonus not found.', http_status=status.HTTP_404_NOT_FOUND)

        if bonus.status != ReferralBonus.STATUS_APPROVED:
            return error(
                'Only approved bonuses can be marked as paid.',
                http_status=status.HTTP_409_CONFLICT,
            )

        if 'notes' in request.data:
            bonus.notes = str(request.data['notes']).strip()

        bonus.status  = ReferralBonus.STATUS_PAID
        bonus.paid_by = request.user
        bonus.paid_at = tz.now()
        bonus.save(update_fields=['notes', 'status', 'paid_by', 'paid_at', 'updated_at'])

        AuditLog.objects.create(
            user=request.user, action='referral_bonus_paid', module='recruitment',
            object_id=str(bonus.pk),
            changes={'referrer': bonus.referrer.employee_id, 'amount': str(bonus.bonus_amount)},
            branch=bonus.referrer.branch,
            ip_address=get_client_ip(request),
        )
        logger.info('Referral bonus %s marked paid by %s', pk, request.user.email)
        return success(
            f'Bonus of ₹{bonus.bonus_amount} marked as paid for {bonus.referrer.full_name}.',
            ReferralBonusSerializer(bonus).data,
        )


# ── Bulk Candidate Import ─────────────────────────────────────────────────────

_IMPORT_COL_MAP = {
    'full name': 'name',         'full_name': 'name',
    'candidate name': 'name',    'candidate_name': 'name',     'name': 'name',
    'email': 'email',            'email address': 'email',     'email_address': 'email',
    'phone': 'phone',            'mobile': 'phone',            'phone number': 'phone',
    'mobile number': 'phone',    'phone_number': 'phone',
    'position': 'position_applied',        'position applied': 'position_applied',
    'position_applied': 'position_applied', 'job title': 'position_applied',
    'role': 'position_applied',
    'branch': 'branch_name',     'branch name': 'branch_name', 'branch_name': 'branch_name',
    'interview date': 'interview_date',    'interview_date': 'interview_date',
    'date': 'interview_date',
    'interview mode': 'interview_mode',    'interview_mode': 'interview_mode',
    'mode': 'interview_mode',
    'notes': 'notes',            'remarks': 'notes',           'comments': 'notes',
}

_MAX_IMPORT_ROWS = 1000
_MAX_IMPORT_BYTES = 5 * 1024 * 1024  # 5 MB


def _normalize_import_headers(row_dict: dict) -> dict:
    """Map raw CSV/XLSX column names to the serializer's expected field names."""
    result = {}
    for key, value in row_dict.items():
        mapped = _IMPORT_COL_MAP.get((key or '').strip().lower(), key)
        if mapped not in result:
            result[mapped] = value.strip() if isinstance(value, str) else (value or '')
    return result


def _parse_csv_rows(file) -> tuple:
    """Return (list_of_row_dicts, error_message_or_None)."""
    try:
        content = file.read().decode('utf-8-sig')
        reader  = csv.DictReader(io.StringIO(content))
        return [dict(row) for row in reader], None
    except Exception as exc:
        return [], f'Failed to read CSV file: {exc}'


def _xlsx_cell_to_str(value) -> str:
   
    import datetime as _dt
    if isinstance(value, _dt.datetime):
        return value.strftime('%Y-%m-%d')
    if isinstance(value, _dt.date):
        return value.strftime('%Y-%m-%d')
    return str(value).strip() if value is not None else ''


def _parse_xlsx_rows(file) -> tuple:
    """Return (list_of_row_dicts, error_message_or_None)."""
    try:
        import openpyxl  # noqa: PLC0415
    except ImportError:
        return [], 'Excel support is unavailable on this server. Upload a .csv file instead.'
    try:
        wb       = openpyxl.load_workbook(file, read_only=True, data_only=True)
        ws       = wb.active
        row_iter = ws.iter_rows(values_only=True)
        headers  = [str(h).strip() if h is not None else '' for h in next(row_iter, [])]
        if not any(headers):
            wb.close()
            return [], 'The Excel file has no header row.'
        rows = []
        for row_values in row_iter:
            if all(v is None for v in row_values):
                continue
            rows.append({
                headers[i]: _xlsx_cell_to_str(v)
                for i, v in enumerate(row_values)
                if i < len(headers)
            })
        wb.close()
        return rows, None
    except Exception as exc:
        return [], f'Failed to read Excel file: {exc}'


class CandidateBulkImportView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes     = [MultiPartParser]

    def post(self, request):
        if not _has_perm(request.user, 'recruitment.create'):
            return error(
                'Only HR and System Admin users can import candidates.',
                http_status=status.HTTP_403_FORBIDDEN,
            )

        upload = request.FILES.get('file')
        if not upload:
            return error(
                'No file provided. Send file= as multipart/form-data.',
                http_status=status.HTTP_400_BAD_REQUEST,
            )
        if upload.size > _MAX_IMPORT_BYTES:
            return error(
                'File exceeds the 5 MB limit. Split the file and try again.',
                http_status=status.HTTP_400_BAD_REQUEST,
            )

        fname = upload.name.lower()
        if fname.endswith('.csv'):
            rows, parse_err = _parse_csv_rows(upload)
        elif fname.endswith('.xlsx') or fname.endswith('.xls'):
            rows, parse_err = _parse_xlsx_rows(upload)
        else:
            return error(
                'Unsupported file type. Upload a .csv or .xlsx file.',
                http_status=status.HTTP_400_BAD_REQUEST,
            )

        if parse_err:
            return error(parse_err, http_status=status.HTTP_400_BAD_REQUEST)
        if not rows:
            return error(
                'The file contains no data rows.',
                http_status=status.HTTP_400_BAD_REQUEST,
            )
        if len(rows) > _MAX_IMPORT_ROWS:
            return error(
                f'File contains {len(rows)} rows. Maximum allowed per import is '
                f'{_MAX_IMPORT_ROWS}. Split the file and upload in batches.',
                http_status=status.HTTP_400_BAD_REQUEST,
            )

        # Non-admins import only into their own branch — the same rule as adding one candidate
        # (_scoped_candidate_branch): a blank branch becomes theirs, another branch is refused.
        own_branch = None
        if not _has_perm(request.user, 'settings.edit'):
            user_branch = (getattr(request.user, 'branch', '') or '').strip()
            if not user_branch:
                return error('Your account is not assigned to a branch. Contact an administrator.')
            from apps.branch.models import Branch as _Branch
            own_branch = _Branch.objects.filter(branch_name__iexact=user_branch).first()
            if own_branch is None:
                return error('Your assigned branch could not be found. Contact an administrator.')

        # Pre-load branch lookup once for the entire batch.
        from apps.branch.models import Branch
        branch_map: dict = {}
        for b in Branch.objects.only('id', 'branch_name', 'branch_code'):
            branch_map[b.branch_name.strip().lower()] = b
            if b.branch_code:
                branch_map[b.branch_code.strip().lower()] = b

        # Pre-load existing emails + phones for DB-level duplicate detection.
        # Case-insensitive, like manual entry and referrals (row emails are lower-cased).
        existing_emails: set = {e.lower() for e in Candidate.objects.values_list('email', flat=True)}
        existing_phones: set = set(
            Candidate.objects
            .exclude(phone='')
            .exclude(phone__isnull=True)
            .values_list('phone', flat=True)
        )

        # Track values seen in this file for intra-file duplicate detection.
        seen_emails: set = set()
        seen_phones: set = set()

        to_create:      list = []
        to_create_meta: list = []
        row_errors:     list = []
        skipped_rows:   list = []

        for i, raw in enumerate(rows, start=2):  # row 1 is the header
            row = _normalize_import_headers(raw)
            ser = CandidateBulkImportRowSerializer(data=row)

            if not ser.is_valid():
                for field, msgs in ser.errors.items():
                    row_errors.append({
                        'row':     i,
                        'field':   field,
                        'message': msgs[0] if isinstance(msgs, list) else str(msgs),
                    })
                continue

            data  = ser.validated_data
            email = data['email']
            phone = (data.get('phone') or '').strip()

            # Duplicates are skipped silently — not treated as failures.
            if email in existing_emails or email in seen_emails:
                skipped_rows.append({
                    'row':        i,
                    'identifier': email,
                    'reason':     'Already exists',
                })
                continue

            if phone and (phone in existing_phones or phone in seen_phones):
                skipped_rows.append({
                    'row':        i,
                    'identifier': email,
                    'reason':     'Phone number already exists',
                })
                continue

            branch     = None
            branch_raw = (data.get('branch_name') or '').strip()
            if own_branch is not None:
                branch = own_branch
                if branch_raw and branch_map.get(branch_raw.lower()) != own_branch:
                    row_errors.append({
                        'row':        i,
                        'field':      'branch',
                        'identifier': email,
                        'message':    f'You can only import candidates for your own branch ({own_branch.branch_name}).',
                    })
                    continue
            elif branch_raw:
                branch = branch_map.get(branch_raw.lower())
                if branch is None:
                    row_errors.append({
                        'row':        i,
                        'field':      'branch',
                        'identifier': email,
                        'message':    (
                            f'Branch "{branch_raw}" not found. '
                            'Use an existing branch name or branch code.'
                        ),
                    })
                    continue

            to_create.append(Candidate(
                name             = data['name'],
                email            = email,
                phone            = phone,
                position_applied = data['position_applied'],
                branch           = branch,
                interview_date   = data.get('interview_date'),
                interview_mode   = data.get('interview_mode') or '',
                notes            = data.get('notes') or '',
                status           = 'pending',
                added_by         = request.user,
                source           = Candidate.SOURCE_BULK_IMPORT,
            ))
            to_create_meta.append({'row': i, 'identifier': email})
            seen_emails.add(email)
            if phone:
                seen_phones.add(phone)

        created_count = 0
        created_rows  = []
        if to_create:
            with transaction.atomic():
                Candidate.objects.bulk_create(to_create)
                CandidateInterview.objects.bulk_create([
                    CandidateInterview(candidate=c, round_no=1, created_by=request.user, **_round_values(c))
                    for c in to_create if c.interview_date
                ])
                created_count = len(to_create)
                created_rows  = to_create_meta

        total         = len(rows)
        skipped_count = len(skipped_rows)
        failed        = len(row_errors)

        AuditLog.objects.create(
            user       = request.user,
            action     = 'bulk_candidate_import',
            module     = 'recruitment',
            changes    = {
                'total_rows': total,
                'created':    created_count,
                'skipped':    skipped_count,
                'failed':     failed,
            },
            ip_address = get_client_ip(request),
        )

        logger.info(
            'Bulk import by %s: %d created, %d skipped, %d failed (total %d)',
            request.user.email, created_count, skipped_count, failed, total,
        )

        return success(
            'Bulk import completed.',
            data={
                'total_rows':   total,
                'created':      created_count,
                'skipped':      skipped_count,
                'failed':       failed,
                'created_rows': created_rows,
                'skipped_rows': skipped_rows,
                'errors':       row_errors,
            },
            http_status=status.HTTP_200_OK if failed == 0 else status.HTTP_207_MULTI_STATUS,
        )


# ─── Candidate Bulk Import — Sample Template ──────────────────────────────────

class CandidateBulkImportSampleView(APIView):
   
    permission_classes = [IsAuthenticated]

    def perform_content_negotiation(self, request, force=False):
        # ?format= selects csv/xlsx file type, not DRF response renderer.
        # Bypass DRF's renderer filtering to prevent Http404 on unknown formats.
        from rest_framework.renderers import JSONRenderer
        return (JSONRenderer(), 'application/json')

    _HEADERS = [
        'Candidate Name', 'Email', 'Mobile Number', 'Position Applied',
        'Branch', 'Interview Date', 'Interview Mode', 'Notes',
    ]
    _SAMPLE_ROWS = [
        [
            'Rahul Sharma', 'rahul.sharma@email.com', '9876543210',
            'Software Engineer', 'Mumbai HQ', '2026-07-25', 'In-Person', '',
        ],
        [
            'Priya Patel', 'priya.patel@email.com', '9123456789',
            'Product Manager', 'Delhi Branch', '2026-07-26', 'Video Call', 'Strong candidate',
        ],
    ]

    def get(self, request):
        if not _has_perm(request.user, 'recruitment.view'):
            return error(
                'You do not have permission to download the candidate import template.',
                http_status=status.HTTP_403_FORBIDDEN,
            )

        from core.file_utils import build_sample_csv, build_sample_xlsx, _CSV_MIME, _XLSX_MIME

        fmt = request.query_params.get('format', 'csv').lower().strip()
        if fmt == 'xlsx':
            content  = build_sample_xlsx(self._HEADERS, self._SAMPLE_ROWS, 'Candidate Import')
            filename = 'candidate_import_sample.xlsx'
            mime     = _XLSX_MIME
        else:
            content  = build_sample_csv(self._HEADERS, self._SAMPLE_ROWS)
            filename = 'candidate_import_sample.csv'
            mime     = _CSV_MIME

        response = HttpResponse(content, content_type=mime)
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        return response
