"""
Public application forms: field configuration, answer and resume validation,
the anti-bot fill token, and the atomic submission that turns an application
into a Pending candidate on the Interview List.

Views live in views_applications.py; this module has no request handling.
"""
from __future__ import annotations

import json
import logging
import re
import secrets
import time
import zipfile
from datetime import date
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.core import signing
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import URLValidator, validate_email
from django.db import connection, transaction
from django.db.models import F, Q
from django.utils import timezone

from .models import (
    ApplicationForm, ApplicationFormVersion, ApplicationLink, Candidate, CandidateApplication, CandidateLog,
)
from .serializers import _NAME_RE, _PHONE_RE, _POSITION_RE

logger = logging.getLogger(__name__)


class ApplicationError(Exception):
    """A problem the person filling in or configuring the form can fix."""

    def __init__(self, message: str, field: str = ''):
        super().__init__(message)
        self.message = message
        self.field = field


# ─── Field configuration ──────────────────────────────────────────────────────

TYPE_TEXT, TYPE_TEXTAREA, TYPE_NUMBER, TYPE_DATE = 'text', 'textarea', 'number', 'date'
TYPE_DROPDOWN, TYPE_CHECKBOX, TYPE_MULTISELECT = 'dropdown', 'checkbox', 'multiselect'
TYPE_EMAIL, TYPE_PHONE, TYPE_URL, TYPE_FILE = 'email', 'phone', 'url', 'file'

CUSTOM_FIELD_TYPES = (TYPE_TEXT, TYPE_TEXTAREA, TYPE_NUMBER, TYPE_DATE, TYPE_DROPDOWN, TYPE_MULTISELECT,
                      TYPE_CHECKBOX)
# Field types whose answer must come from HR's list of options.
OPTION_FIELD_TYPES = (TYPE_DROPDOWN, TYPE_MULTISELECT)

# key: (type, label, visible, required, locked, extra defaults)
# Locked fields identify the candidate and are always shown and mandatory.
STANDARD_FIELDS = {
    'full_name':             (TYPE_TEXT,   'Full name',                True,  True,  True,  {'max_length': 200}),
    'email':                 (TYPE_EMAIL,  'Email address',            True,  True,  True,  {}),
    'phone':                 (TYPE_PHONE,  'Mobile number',            True,  True,  False, {}),
    'resume':                (TYPE_FILE,   'Resume (PDF, DOC or DOCX)', True, False, False, {}),
    'current_location':      (TYPE_TEXT,   'Current location',         False, False, False, {'max_length': 150}),
    'total_experience':      (TYPE_NUMBER, 'Total experience (years)', False, False, False, {'min': 0, 'max': 60}),
    'current_company':       (TYPE_TEXT,   'Current company',          False, False, False, {'max_length': 200}),
    'current_designation':   (TYPE_TEXT,   'Current designation',      False, False, False, {'max_length': 150}),
    'notice_period_days':    (TYPE_NUMBER, 'Notice period (days)',     False, False, False, {'min': 0, 'max': 365}),
    'current_ctc':           (TYPE_NUMBER, 'Current CTC (annual)',     False, False, False, {'min': 0}),
    'expected_ctc':          (TYPE_NUMBER, 'Expected CTC (annual)',    False, False, False, {'min': 0}),
    'highest_qualification': (TYPE_TEXT,   'Highest qualification',    False, False, False, {'max_length': 200}),
    'linkedin_url':          (TYPE_URL,    'LinkedIn profile URL',     False, False, False, {}),
}
LOCKED_FIELDS = tuple(k for k, spec in STANDARD_FIELDS.items() if spec[4])

MAX_FIELDS        = 40
MAX_OPTIONS       = 50
_KEY_RE           = re.compile(r'^[a-z][a-z0-9_]{0,49}$')
_TEXT_MAX         = {TYPE_TEXT: 500, TYPE_TEXTAREA: 5000}
_TEXT_DEFAULT_MAX = {TYPE_TEXT: 200, TYPE_TEXTAREA: 2000}
_NUMBER_LIMIT     = Decimal('1000000000000')


def default_form_fields() -> list[dict]:
    """Every standard field, in order, with its default visibility."""
    return [_standard_field(key) for key in STANDARD_FIELDS]


def _standard_field(key: str, **overrides) -> dict:
    ftype, label, visible, required, _locked, extra = STANDARD_FIELDS[key]
    field = {'key': key, 'label': label, 'type': ftype, 'standard': True, 'visible': visible,
             'required': required, 'help_text': '', 'options': [], 'max_length': None, 'min': None, 'max': None}
    field.update(extra)
    field.update(overrides)
    return field


def _bool(value) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ('1', 'true', 'yes', 'on')


def _number_or_none(value, label: str, what: str):
    if value in (None, ''):
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ApplicationError(f'"{label}": the {what} must be a number.')
    if not number.is_finite() or abs(number) > _NUMBER_LIMIT:
        raise ApplicationError(f'"{label}": the {what} is out of range.')
    return int(number) if number == number.to_integral_value() else float(number)


def clean_form_fields(raw) -> list[dict]:
    """Validate and normalise a form's field list as HR configured it.
    Raises ApplicationError with a message HR can act on."""
    if not isinstance(raw, list) or not raw:
        raise ApplicationError('Add at least one field to the form.')
    if len(raw) > MAX_FIELDS:
        raise ApplicationError(f'A form can have at most {MAX_FIELDS} fields.')

    cleaned, seen = [], set()
    for item in raw:
        if not isinstance(item, dict):
            raise ApplicationError('Each field must be an object.')
        key = str(item.get('key') or '').strip()
        if not _KEY_RE.match(key):
            raise ApplicationError(f'Field key "{key[:50]}" is invalid. Use lowercase letters, numbers and underscores.')
        if key in seen:
            raise ApplicationError(f'Field key "{key}" is used more than once.')
        seen.add(key)

        label = str(item.get('label') or '').strip()
        if not label or len(label) > 120:
            raise ApplicationError(f'Field "{key}" needs a label of 1 to 120 characters.')
        help_text = str(item.get('help_text') or '').strip()
        if len(help_text) > 300:
            raise ApplicationError(f'"{label}": help text must be 300 characters or fewer.')

        if key in STANDARD_FIELDS:
            ftype, _label, _visible, _required, locked, extra = STANDARD_FIELDS[key]
            standard = True
        else:
            ftype = str(item.get('type') or '').strip()
            if ftype not in CUSTOM_FIELD_TYPES:
                raise ApplicationError(f'"{label}": choose a valid field type.')
            locked, extra, standard = False, {}, False

        visible  = True if locked else _bool(item.get('visible', True))
        required = True if locked else (visible and _bool(item.get('required', False)))

        field = {'key': key, 'label': label, 'type': ftype, 'standard': standard, 'visible': visible,
                 'required': required, 'help_text': help_text, 'options': [],
                 'max_length': None, 'min': None, 'max': None}

        if ftype in OPTION_FIELD_TYPES:
            options = item.get('options') or []
            if not isinstance(options, list):
                raise ApplicationError(f'"{label}": options must be a list.')
            options = [str(o).strip() for o in options if str(o).strip()]
            if not options:
                raise ApplicationError(f'"{label}": add at least one option.')
            if len(options) > MAX_OPTIONS:
                raise ApplicationError(f'"{label}": at most {MAX_OPTIONS} options are allowed.')
            if any(len(o) > 100 for o in options):
                raise ApplicationError(f'"{label}": each option must be 100 characters or fewer.')
            if len({o.lower() for o in options}) != len(options):
                raise ApplicationError(f'"{label}": options must be unique.')
            field['options'] = options

        if ftype in _TEXT_MAX:
            limit = _TEXT_MAX[ftype]
            if standard:
                field['max_length'] = extra.get('max_length', _TEXT_DEFAULT_MAX[ftype])
            else:
                max_length = item.get('max_length')
                if max_length in (None, ''):
                    max_length = _TEXT_DEFAULT_MAX[ftype]
                try:
                    max_length = int(max_length)
                except (TypeError, ValueError):
                    raise ApplicationError(f'"{label}": maximum length must be a whole number.')
                if not 1 <= max_length <= limit:
                    raise ApplicationError(f'"{label}": maximum length must be between 1 and {limit}.')
                field['max_length'] = max_length

        if ftype == TYPE_NUMBER:
            minimum = _number_or_none(item.get('min', extra.get('min')), label, 'minimum')
            maximum = _number_or_none(item.get('max', extra.get('max')), label, 'maximum')
            if standard:
                # HR may narrow a standard number's range, never widen it past its built-in limits.
                if extra.get('min') is not None and (minimum is None or minimum < extra['min']):
                    minimum = extra['min']
                if extra.get('max') is not None and (maximum is None or maximum > extra['max']):
                    maximum = extra['max']
            if minimum is not None and maximum is not None and minimum > maximum:
                raise ApplicationError(f'"{label}": the minimum cannot be greater than the maximum.')
            field['min'], field['max'] = minimum, maximum

        cleaned.append(field)

    missing = [STANDARD_FIELDS[k][1] for k in LOCKED_FIELDS if k not in seen]
    if missing:
        raise ApplicationError(f'{" and ".join(missing)} must stay on the form — they identify the candidate.')
    return cleaned


def public_field(field: dict) -> dict:
    """What the public page needs to render one field — nothing internal."""
    return {k: field.get(k) for k in
            ('key', 'label', 'type', 'required', 'help_text', 'options', 'max_length', 'min', 'max')}


def visible_fields(fields: list[dict]) -> list[dict]:
    return [f for f in fields if f.get('visible')]


# ─── Resume ───────────────────────────────────────────────────────────────────

RESUME_MAX_BYTES = 5 * 1024 * 1024
RESUME_CONTENT_TYPES = {
    'pdf':  'application/pdf',
    'doc':  'application/msword',
    'docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
}
_OLE_MAGIC = bytes.fromhex('D0CF11E0A1B11AE1')


def detect_resume_format(head: bytes, upload=None) -> str | None:
    """The real format from the file's own bytes (never its name or the browser's
    content type). DOCX is a ZIP: it must also contain a Word document part."""
    if head.startswith(b'%PDF-'):
        return 'pdf'
    if head.startswith(_OLE_MAGIC):
        return 'doc'
    if head.startswith(b'PK\x03\x04') and upload is not None:
        try:
            upload.seek(0)
            with zipfile.ZipFile(upload) as archive:
                names = set(archive.namelist())
        except (zipfile.BadZipFile, OSError, ValueError):
            return None
        finally:
            upload.seek(0)
        if 'word/document.xml' in names and '[Content_Types].xml' in names:
            return 'docx'
    return None


def validate_resume(upload) -> str:
    """Returns 'pdf' | 'doc' | 'docx' or raises ApplicationError(field='resume')."""
    name = (getattr(upload, 'name', '') or '').lower()
    ext = name.rsplit('.', 1)[-1] if '.' in name else ''
    if ext not in RESUME_CONTENT_TYPES:
        raise ApplicationError('Upload your resume as a PDF, DOC or DOCX file.', 'resume')
    size = getattr(upload, 'size', None) or 0
    if size <= 0:
        raise ApplicationError('The resume file is empty.', 'resume')
    if size > RESUME_MAX_BYTES:
        raise ApplicationError('The resume must be 5 MB or smaller.', 'resume')
    upload.seek(0)
    head = upload.read(8)
    upload.seek(0)
    fmt = detect_resume_format(head, upload)
    if fmt is None or fmt != ext:
        raise ApplicationError(
            'The resume could not be read as a PDF, DOC or DOCX file. Please upload the original document.',
            'resume')
    return fmt


def safe_display_name(filename: str, fmt: str) -> str:
    """The original filename for HR's download, stripped of path parts and control characters."""
    base = (filename or '').replace('\\', '/').rsplit('/', 1)[-1]
    base = re.sub(r'[\x00-\x1f\x7f"]', '', base).strip() or 'resume'
    stem = base.rsplit('.', 1)[0][:100] or 'resume'
    return f'{stem}.{fmt}'


# ─── Answers ──────────────────────────────────────────────────────────────────

def _is_blank(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip()) or value is False


def clean_answers(fields: list[dict], raw_answers, resume_upload=None) -> tuple[dict, str | None]:
    """Validate a submission against the published fields the candidate saw.
    Returns (answers, resume_format). Raises ApplicationError naming the field."""
    if not isinstance(raw_answers, dict):
        raise ApplicationError('The application could not be read. Please reload the page and try again.')

    answers: dict = {}
    resume_format = None
    for field in visible_fields(fields):
        key, label, ftype = field['key'], field['label'], field['type']

        if ftype == TYPE_FILE:
            if resume_upload is None:
                if field.get('required'):
                    raise ApplicationError(f'{label} is required.', key)
                continue
            resume_format = validate_resume(resume_upload)
            continue

        value = raw_answers.get(key)
        if isinstance(value, str):
            value = value.strip()
        if ftype == TYPE_CHECKBOX:
            value = _bool(value) if value not in (None, '') else False
        if ftype == TYPE_MULTISELECT:
            if value in (None, ''):
                value = []
            if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                raise ApplicationError(f'{label} is not valid.', key)
            value = [v.strip() for v in value if v.strip()]
            if not value:
                if field.get('required'):
                    raise ApplicationError(f'Choose at least one option for {label}.', key)
                continue
            answers[key] = _clean_value(field, value)
            continue
        if _is_blank(value):
            if field.get('required'):
                raise ApplicationError(
                    f'Please tick "{label}".' if ftype == TYPE_CHECKBOX else f'{label} is required.', key)
            continue
        if isinstance(value, (list, dict)):
            raise ApplicationError(f'{label} is not valid.', key)
        answers[key] = _clean_value(field, value)

    if resume_upload is not None and resume_format is None:
        # A file was sent but the form has no visible resume field.
        raise ApplicationError('This form does not accept file uploads.', 'resume')
    return answers, resume_format


def _clean_value(field: dict, value):
    key, label, ftype = field['key'], field['label'], field['type']

    if key == 'full_name':
        value = re.sub(r'\s+', ' ', str(value))
        if len(value) > 200 or not _NAME_RE.match(value):
            raise ApplicationError('Enter your name using letters, spaces, apostrophes, hyphens and periods only.', key)
        return value

    if ftype == TYPE_EMAIL:
        value = str(value).lower()
        try:
            validate_email(value)
        except DjangoValidationError:
            raise ApplicationError('Enter a valid email address.', key)
        if len(value) > 254:
            raise ApplicationError('Enter a valid email address.', key)
        return value

    if ftype == TYPE_PHONE:
        value = re.sub(r'[\s-]', '', str(value))
        if not _PHONE_RE.match(value):
            raise ApplicationError('Enter a valid mobile number (10 to 15 digits, optionally starting with +).', key)
        return value

    if ftype == TYPE_URL:
        value = str(value)
        if len(value) > 500:
            raise ApplicationError(f'{label} must be 500 characters or fewer.', key)
        try:
            URLValidator(schemes=['http', 'https'])(value)
        except DjangoValidationError:
            raise ApplicationError(f'Enter a valid link for {label} (starting with https://).', key)
        return value

    if ftype in (TYPE_TEXT, TYPE_TEXTAREA):
        value = str(value)
        if ftype == TYPE_TEXT:
            value = re.sub(r'\s+', ' ', value)
        if re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', value):
            raise ApplicationError(f'{label} contains characters that are not allowed.', key)
        max_length = field.get('max_length') or _TEXT_DEFAULT_MAX[ftype]
        if len(value) > max_length:
            raise ApplicationError(f'{label} must be {max_length} characters or fewer.', key)
        return value

    if ftype == TYPE_NUMBER:
        try:
            number = Decimal(str(value))
        except (InvalidOperation, ValueError):
            raise ApplicationError(f'{label} must be a number.', key)
        if not number.is_finite() or abs(number) > _NUMBER_LIMIT:
            raise ApplicationError(f'{label} must be a number.', key)
        if field.get('min') is not None and number < Decimal(str(field['min'])):
            raise ApplicationError(f'{label} must be at least {field["min"]}.', key)
        if field.get('max') is not None and number > Decimal(str(field['max'])):
            raise ApplicationError(f'{label} must be at most {field["max"]}.', key)
        return format(number.normalize(), 'f')

    if ftype == TYPE_DATE:
        try:
            parsed = date.fromisoformat(str(value))
        except ValueError:
            raise ApplicationError(f'{label} must be a valid date.', key)
        if not 1900 <= parsed.year <= 2100:
            raise ApplicationError(f'{label} must be a valid date.', key)
        return parsed.isoformat()

    if ftype == TYPE_DROPDOWN:
        value = str(value)
        if value not in (field.get('options') or []):
            raise ApplicationError(f'Choose one of the listed options for {label}.', key)
        return value

    if ftype == TYPE_MULTISELECT:
        options = field.get('options') or []
        if any(v not in options for v in value):
            raise ApplicationError(f'Choose only the listed options for {label}.', key)
        return [o for o in options if o in value]      # the form's order, no repeats

    if ftype == TYPE_CHECKBOX:
        return True

    raise ApplicationError(f'{label} is not valid.', key)


def parse_answers(raw) -> dict:
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, str) or len(raw) > 200_000:
        raise ApplicationError('The application could not be read. Please reload the page and try again.')
    try:
        return json.loads(raw)
    except ValueError:
        raise ApplicationError('The application could not be read. Please reload the page and try again.')


def display_answers(fields: list[dict], answers: dict) -> list[dict]:
    """The submitted answers in form order with the labels the candidate saw (for HR)."""
    rows = []
    for field in fields:
        if field['type'] == TYPE_FILE or field['key'] not in answers:
            continue
        value = answers[field['key']]
        if field['type'] == TYPE_CHECKBOX:
            value = 'Yes' if value else 'No'
        elif field['type'] == TYPE_MULTISELECT and isinstance(value, list):
            value = ', '.join(value)
        rows.append({'key': field['key'], 'label': field['label'], 'type': field['type'], 'value': value})
    return rows


# ─── Anti-bot fill token ──────────────────────────────────────────────────────

_FILL_SALT = 'recruitment.public-application.fill'
FILL_TOKEN_MAX_AGE = 7 * 24 * 3600


def min_fill_seconds() -> int:
    return int(getattr(settings, 'PUBLIC_APPLICATION_MIN_FILL_SECONDS', 4))


def issue_fill_token(link: ApplicationLink) -> str:
    return signing.dumps({'l': link.token, 't': int(time.time())}, salt=_FILL_SALT, compress=True)


def fill_token_age(token: str, link: ApplicationLink) -> float | None:
    """Seconds since the form was served, or None if the token is missing, forged,
    too old or for another link."""
    try:
        data = signing.loads(token or '', salt=_FILL_SALT, max_age=FILL_TOKEN_MAX_AGE)
    except signing.BadSignature:
        return None
    if not isinstance(data, dict) or data.get('l') != link.token:
        return None
    try:
        return time.time() - float(data.get('t'))
    except (TypeError, ValueError):
        return None


# ─── Links ────────────────────────────────────────────────────────────────────

def new_link_token() -> str:
    return secrets.token_urlsafe(24)


def clean_position(value) -> str:
    value = re.sub(r'\s+', ' ', str(value or '')).strip()
    if not value:
        raise ApplicationError('Position is required.', 'position')
    if len(value) > 200:
        raise ApplicationError('Position must be 200 characters or fewer.', 'position')
    if not _POSITION_RE.match(value):
        raise ApplicationError(
            'Position can only contain letters, spaces, and & / . - — no numbers or other special characters.',
            'position')
    return value


LINK_OK, LINK_UNAVAILABLE, LINK_INACTIVE, LINK_EXPIRED, LINK_FULL = 'ok', 'unavailable', 'inactive', 'expired', 'full'

LINK_MESSAGES = {
    LINK_UNAVAILABLE: 'This application link is not available.',
    LINK_INACTIVE:    'This application link is no longer accepting applications.',
    LINK_EXPIRED:     'This application link has expired.',
    LINK_FULL:        'This application link is no longer accepting applications.',
}


def link_state(link: ApplicationLink | None) -> str:
    if link is None or not link.form.is_active or link.form.current_version_id is None:
        return LINK_UNAVAILABLE
    if not link.is_active:
        return LINK_INACTIVE
    if link.expires_at and link.expires_at <= timezone.now():
        return LINK_EXPIRED
    if link.max_submissions is not None and link.submission_count >= link.max_submissions:
        return LINK_FULL
    return LINK_OK


def link_status_label(link: ApplicationLink) -> str:
    state = link_state(link)
    return {LINK_OK: 'active', LINK_UNAVAILABLE: 'form_unavailable', LINK_INACTIVE: 'inactive',
            LINK_EXPIRED: 'expired', LINK_FULL: 'limit_reached'}[state]


# ─── Forms ────────────────────────────────────────────────────────────────────

def publish_form(form: ApplicationForm, user) -> ApplicationFormVersion:
    """Freeze the draft into the next version. Links switch to it at once; a
    candidate still on the old version is asked to review the updated form."""
    fields = clean_form_fields(form.fields)
    with transaction.atomic():
        locked = ApplicationForm.objects.select_for_update().get(pk=form.pk)
        last = locked.versions.order_by('-version').values_list('version', flat=True).first() or 0
        version = ApplicationFormVersion.objects.create(
            form=locked, version=last + 1, fields=fields, published_by=user)
        locked.fields = fields
        locked.current_version = version
        locked.save(update_fields=['fields', 'current_version', 'updated_at'])
    form.refresh_from_db()
    return version


# ─── Submission ───────────────────────────────────────────────────────────────

RESULT_CREATED, RESULT_EXISTING = 'created', 'existing'

# Namespace for pg_advisory_xact_lock(int, int): "public application, by email".
_EMAIL_LOCK_NAMESPACE = 731_406


class LinkClosedDuringSubmit(Exception):
    """The link closed, filled up or its form changed while this submission was in flight."""


def submit_application(*, link: ApplicationLink, version: ApplicationFormVersion, answers: dict,
                       resume_upload=None, resume_format: str | None = None, ip_address=None):
    """
    Create the Pending candidate and its application in one transaction.

    Duplicate prevention: an advisory lock on the lower-cased email serialises
    concurrent submissions for the same address (also from other links), so the
    existence check below cannot race. An existing candidate is never changed —
    the attempt is only logged on it — and the caller answers exactly as for a
    new application, so the public page never reveals who is registered.

    The link's counter is bumped last with a conditional UPDATE that re-checks
    active / expiry / limit / form version under a row lock: a link that closed
    mid-submission raises LinkClosedDuringSubmit and everything rolls back.

    Returns (result, candidate). Notifications are left to the caller (after commit).
    """
    from apps.accounts.models import AuditLog

    email = answers['email']
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute('SELECT pg_advisory_xact_lock(%s, hashtext(%s))',
                           [_EMAIL_LOCK_NAMESPACE, f'{connection.schema_name}:{email}'])

        existing = Candidate.objects.filter(email__iexact=email).order_by('pk').first()
        if existing is not None:
            CandidateLog.objects.create(
                candidate=existing, log_type=CandidateLog.TYPE_WARN,
                title='Applied again through an application link',
                description=(f'Position: {link.position}. The existing record was not changed and '
                             'the new submission was not stored.'),
            )
            return RESULT_EXISTING, existing

        candidate = Candidate.objects.create(
            name=answers['full_name'],
            email=email,
            phone=answers.get('phone', ''),
            position_applied=link.position,
            branch=link.branch,
            status=Candidate.STATUS_PENDING,
            source=Candidate.SOURCE_PUBLIC_LINK,
        )
        application = CandidateApplication(
            candidate=candidate, link=link, form_version=version, answers=answers)
        if resume_upload is not None and resume_format:
            application.resume_name = safe_display_name(resume_upload.name, resume_format)
            application.resume_type = resume_format
            application.resume.save(f'resume.{resume_format}', resume_upload, save=False)
        application.save()

        CandidateLog.objects.create(
            candidate=candidate, log_type=CandidateLog.TYPE_INFO,
            title='Applied through application link',
            description=f'Form: {link.form.name} (version {version.version}). Position: {link.position}.',
        )
        AuditLog.objects.create(
            user=None, action='candidate_applied', module='recruitment', object_id=str(candidate.pk),
            changes={'position': link.position, 'link_id': link.pk, 'form_version': version.version},
            branch=link.branch.branch_name if link.branch else '', ip_address=ip_address,
        )

        now = timezone.now()
        bumped = (ApplicationLink.objects
                  .filter(pk=link.pk, is_active=True, form__is_active=True, form__current_version_id=version.pk)
                  .filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now))
                  .filter(Q(max_submissions__isnull=True) | Q(submission_count__lt=F('max_submissions')))
                  .update(submission_count=F('submission_count') + 1, updated_at=now))
        if not bumped:
            raise LinkClosedDuringSubmit()
    return RESULT_CREATED, candidate


# ─── Notifications ────────────────────────────────────────────────────────────

MAX_NOTIFY = 50


def application_recipients(candidate) -> list:
    """Active users who may see this candidate on the Interview List: recruitment
    viewers of the candidate's branch, plus company-wide ones (no branch, or
    company-wide settings access). Same rule as the list and detail views."""
    from django.contrib.auth import get_user_model
    from core.permissions import has_perm
    from .views import _can_access_candidate

    User = get_user_model()
    pool = (User.objects.filter(is_active=True)
            .filter(Q(is_superuser=True) | Q(role__role_permissions__permission__codename__in=[
                'recruitment.view', 'settings.edit']))
            .select_related('role').distinct().order_by('pk')[:500])
    out = []
    for user in pool:
        if has_perm(user, 'recruitment.view') and _can_access_candidate(user, candidate):
            out.append(user)
            if len(out) >= MAX_NOTIFY:
                break
    return out


def notify_application(candidate_id: int, result: str, position: str) -> None:
    """In-app notification + email to HR, and the acknowledgement email to a new
    applicant. Runs after commit; failures are logged, never raised."""
    from apps.notifications.signals import _company_name, _notify, _send_lifecycle_email

    try:
        candidate = Candidate.objects.select_related('branch').get(pk=candidate_id)
    except Candidate.DoesNotExist:
        return
    branch = candidate.branch.branch_name if candidate.branch else ''
    where = f' ({branch})' if branch else ''
    if result == RESULT_CREATED:
        title = 'New job application'
        message = f'{candidate.name} applied for {position}{where} through an application link.'
    else:
        title = 'Existing candidate applied again'
        message = (f'{candidate.name} applied again for {position}{where} through an application link. '
                   'The existing candidate record was not changed.')
    company = _company_name()
    for user in application_recipients(candidate):
        try:
            _notify(user, title, message, 'candidate_applied', 'recruitment', str(candidate.pk))
            if result == RESULT_CREATED:
                _send_lifecycle_email(user, 'candidate_application_hr', {
                    'recipient_name': user.full_name or user.email,
                    'candidate_name': candidate.name,
                    'position':       position,
                    'branch_name':    branch,
                    'company_name':   company,
                })
        except Exception:
            logger.exception('Application notification failed for user %s', user.pk)

    if result == RESULT_CREATED:
        from .tasks import send_application_received_email_task
        try:
            send_application_received_email_task.apply_async(
                args=[connection.schema_name, candidate.pk], retry=False, ignore_result=True)
        except Exception:
            logger.error('Failed to queue application acknowledgement for candidate %s', candidate.pk,
                         exc_info=True)
