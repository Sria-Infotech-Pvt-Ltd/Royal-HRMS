"""
Application forms, shareable application links, and the public application page.

HR (authenticated, /api/recruitment/):
  application-forms/                       list (recruitment.view) / create (form managers)
  application-forms/defaults/              standard fields + custom field types for the editor
  application-forms/<pk>/                  detail / update draft (form managers)
  application-forms/<pk>/publish/          freeze the draft as the next version
  application-forms/<pk>/duplicate/        copy into a new unpublished form
  application-forms/<pk>/status/           activate / deactivate
  application-links/                       list (branch-scoped) / create (recruitment.edit)
  application-links/<pk>/                  detail / update (activate, expiry, limit, position)
  candidates/<pk>/application/             submitted answers (recruitment.view + candidate access)
  candidates/<pk>/application/resume/      the resume file, streamed (same access)

Form managers: recruitment.edit plus company-wide reach (settings.edit, or a
user with no branch), or a Branch Admin. Forms are shared by every branch, so
a Branch Admin changes only the forms they created (any form can be
duplicated); other branch users use forms but do not change them.

Public (no login, rate-limited, /api/public/apply/<company>/<token>/):
  GET   the published form for the link
  POST  submit an application
"""
from __future__ import annotations

import io
import logging

from django.db import transaction
from django.db.models import Count
from django.http import HttpResponse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.utils.http import content_disposition_header
from rest_framework import status
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.accounts.models import AuditLog, Company
from apps.tenants.models import MODULE_RECRUITMENT, Client
from apps.tenants.utils import get_current_company_code
from core.permissions import has_perm, is_branch_restricted
from core.responses import error, get_client_ip, success

from . import applications as apps_svc
from .applications import ApplicationError
from .models import ApplicationForm, ApplicationLink, Candidate, CandidateApplication
from .views import _DENIED, _can_access_candidate

logger = logging.getLogger(__name__)


# ─── Access helpers ───────────────────────────────────────────────────────────

def _user_branch(user) -> str:
    return (getattr(user, 'branch', '') or '').strip()


def _company_wide(user) -> bool:
    return has_perm(user, 'settings.edit') or not _user_branch(user)


def _can_manage_forms(user) -> bool:
    """May create forms: recruitment.edit plus company-wide reach, or a Branch Admin."""
    return has_perm(user, 'recruitment.edit') and (_company_wide(user) or is_branch_restricted(user))


_NOT_YOUR_FORM = ('You can change only the application forms you created. '
                  'Duplicate this form to make your own version.')


def _can_edit_form(user, form) -> bool:
    """Forms are shared by every branch: company-wide managers change any form;
    a Branch Admin changes only the forms they created (and can duplicate any)."""
    if not _can_manage_forms(user):
        return False
    return _company_wide(user) or form.created_by_id == user.pk


def _links_for(user):
    qs = ApplicationLink.objects.select_related('form', 'form__current_version', 'branch', 'created_by')
    if _company_wide(user):
        return qs
    return qs.filter(branch__branch_name__iexact=_user_branch(user))


def _name(user) -> str:
    return (user.full_name or user.email) if user else ''


def _audit(request, action, object_id, changes):
    AuditLog.objects.create(user=request.user, action=action, module='recruitment', object_id=str(object_id),
                            changes=changes, ip_address=get_client_ip(request))


# ─── Payloads ─────────────────────────────────────────────────────────────────

def _form_payload(form: ApplicationForm, user=None, *, with_fields: bool = True) -> dict:
    version = form.current_version
    if not form.is_active:
        state = 'inactive'
    elif version is None:
        state = 'draft'
    else:
        state = 'published'
    data = {
        'id': form.pk,
        'name': form.name,
        'description': form.description,
        'is_active': form.is_active,
        'status': state,
        'version': version.version if version else None,
        'published_at': version.published_at if version else None,
        'has_unpublished_changes': bool(version) and form.fields != version.fields,
        'link_count': getattr(form, 'link_count', None),
        'application_count': getattr(form, 'application_count', None),
        'created_by_name': _name(form.created_by),
        'updated_at': form.updated_at,
        'can_edit': bool(user) and _can_edit_form(user, form),
    }
    if with_fields:
        data['fields'] = form.fields
        data['published_fields'] = version.fields if version else None
    return data


def _link_payload(link: ApplicationLink, company_code: str) -> dict:
    return {
        'id': link.pk,
        'form': link.form_id,
        'form_name': link.form.name,
        'position': link.position,
        'branch': link.branch_id,
        'branch_name': link.branch.branch_name if link.branch else '',
        'token': link.token,
        'url_path': f'/apply/{company_code}/{link.token}' if company_code else '',
        'is_active': link.is_active,
        'expires_at': link.expires_at,
        'max_submissions': link.max_submissions,
        'submission_count': link.submission_count,
        'status': apps_svc.link_status_label(link),
        'created_by_name': _name(link.created_by),
        'created_at': link.created_at,
    }


def _err(exc: ApplicationError, http_status=status.HTTP_400_BAD_REQUEST):
    return error(exc.message, data={'field': exc.field} if exc.field else None, http_status=http_status)


# ─── Forms (HR) ───────────────────────────────────────────────────────────────

def _forms_qs():
    return (ApplicationForm.objects.select_related('current_version', 'created_by')
            .annotate(link_count=Count('links', distinct=True),
                      application_count=Count('versions__applications', distinct=True)))


class ApplicationFormDefaultsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not has_perm(request.user, 'recruitment.view'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        return success('Form defaults retrieved.', {
            'fields': apps_svc.default_form_fields(),
            'locked_fields': list(apps_svc.LOCKED_FIELDS),
            'custom_field_types': list(apps_svc.CUSTOM_FIELD_TYPES),
            'max_fields': apps_svc.MAX_FIELDS,
            'can_manage': _can_manage_forms(request.user),
        })


class ApplicationFormListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not has_perm(request.user, 'recruitment.view'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        forms = _forms_qs().order_by('-is_active', 'name')
        return success('Application forms retrieved.', {
            'can_manage': _can_manage_forms(request.user),
            'results': [_form_payload(f, request.user, with_fields=False) for f in forms],
        })

    def post(self, request):
        if not _can_manage_forms(request.user):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        name = str(request.data.get('name') or '').strip()
        if not name or len(name) > 150:
            return error('Form name is required (150 characters at most).', data={'field': 'name'})
        description = str(request.data.get('description') or '').strip()[:2000]
        raw_fields = request.data.get('fields')
        try:
            fields = apps_svc.clean_form_fields(raw_fields if raw_fields else apps_svc.default_form_fields())
        except ApplicationError as exc:
            return _err(exc)
        form = ApplicationForm.objects.create(name=name, description=description, fields=fields,
                                              created_by=request.user)
        _audit(request, 'application_form_created', form.pk, {'name': name})
        return success('Application form created.', _form_payload(_forms_qs().get(pk=form.pk), request.user),
                       http_status=status.HTTP_201_CREATED)


class ApplicationFormDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        if not has_perm(request.user, 'recruitment.view'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        form = _forms_qs().filter(pk=pk).first()
        if form is None:
            return error('Form not found.', http_status=status.HTTP_404_NOT_FOUND)
        return success('Application form retrieved.', _form_payload(form, request.user))

    def put(self, request, pk):
        if not _can_manage_forms(request.user):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        form = ApplicationForm.objects.filter(pk=pk).first()
        if form is None:
            return error('Form not found.', http_status=status.HTTP_404_NOT_FOUND)
        if not _can_edit_form(request.user, form):
            return error(_NOT_YOUR_FORM, http_status=status.HTTP_403_FORBIDDEN)
        name = str(request.data.get('name', form.name) or '').strip()
        if not name or len(name) > 150:
            return error('Form name is required (150 characters at most).', data={'field': 'name'})
        try:
            fields = apps_svc.clean_form_fields(request.data.get('fields', form.fields))
        except ApplicationError as exc:
            return _err(exc)
        form.name = name
        form.description = str(request.data.get('description', form.description) or '').strip()[:2000]
        form.fields = fields
        form.save(update_fields=['name', 'description', 'fields', 'updated_at'])
        _audit(request, 'application_form_updated', form.pk, {'name': name})
        msg = ('Draft saved. Publish the form to show these changes on its links.'
               if form.current_version_id else 'Draft saved.')
        return success(msg, _form_payload(_forms_qs().get(pk=form.pk), request.user))


class ApplicationFormPublishView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        if not _can_manage_forms(request.user):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        form = ApplicationForm.objects.select_related('current_version').filter(pk=pk).first()
        if form is None:
            return error('Form not found.', http_status=status.HTTP_404_NOT_FOUND)
        if not _can_edit_form(request.user, form):
            return error(_NOT_YOUR_FORM, http_status=status.HTTP_403_FORBIDDEN)
        if not form.is_active:
            return error('Activate the form before publishing it.')
        if form.current_version and form.current_version.fields == form.fields:
            return error('There are no changes to publish.')
        try:
            version = apps_svc.publish_form(form, request.user)
        except ApplicationError as exc:
            return _err(exc)
        _audit(request, 'application_form_published', form.pk, {'version': version.version})
        return success(f'Version {version.version} published.', _form_payload(_forms_qs().get(pk=form.pk), request.user))


class ApplicationFormDuplicateView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        if not _can_manage_forms(request.user):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        source = ApplicationForm.objects.filter(pk=pk).first()
        if source is None:
            return error('Form not found.', http_status=status.HTTP_404_NOT_FOUND)
        copy = ApplicationForm.objects.create(
            name=f'Copy of {source.name}'[:150], description=source.description,
            fields=source.fields, created_by=request.user)
        _audit(request, 'application_form_duplicated', copy.pk, {'from': source.pk})
        return success('Form duplicated. Publish the copy before sharing it.',
                       _form_payload(_forms_qs().get(pk=copy.pk), request.user), http_status=status.HTTP_201_CREATED)


class ApplicationFormStatusView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        if not _can_manage_forms(request.user):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        form = ApplicationForm.objects.filter(pk=pk).first()
        if form is None:
            return error('Form not found.', http_status=status.HTTP_404_NOT_FOUND)
        if not _can_edit_form(request.user, form):
            return error(_NOT_YOUR_FORM, http_status=status.HTTP_403_FORBIDDEN)
        is_active = apps_svc._bool(request.data.get('is_active'))
        form.is_active = is_active
        form.save(update_fields=['is_active', 'updated_at'])
        _audit(request, 'application_form_status', form.pk, {'is_active': is_active})
        msg = ('Form activated.' if is_active
               else 'Form deactivated. Its links stop accepting applications.')
        return success(msg, _form_payload(_forms_qs().get(pk=form.pk), request.user))


# ─── Links (HR) ───────────────────────────────────────────────────────────────

def _parse_expiry(value):
    """None clears the expiry; anything else must be a future date-time."""
    if value in (None, ''):
        return None
    parsed = parse_datetime(str(value))
    if parsed is None:
        raise ApplicationError('Enter a valid expiry date and time.', 'expires_at')
    if timezone.is_naive(parsed):
        parsed = timezone.make_aware(parsed)
    if parsed <= timezone.now():
        raise ApplicationError('The expiry must be in the future.', 'expires_at')
    return parsed


def _parse_limit(value):
    if value in (None, ''):
        return None
    try:
        limit = int(value)
    except (TypeError, ValueError):
        raise ApplicationError('The submission limit must be a whole number.', 'max_submissions')
    if not 1 <= limit <= 100000:
        raise ApplicationError('The submission limit must be between 1 and 100000.', 'max_submissions')
    return limit


def _resolve_branch(request, raw):
    """Company-wide users choose any active branch (or none: a company-wide link).
    Everyone else always gets their own branch, whatever was sent."""
    from apps.branch.models import Branch
    if not _company_wide(request.user):
        branch = Branch.objects.filter(branch_name__iexact=_user_branch(request.user)).first()
        if branch is None:
            raise ApplicationError('Your assigned branch could not be found. Contact an administrator.', 'branch')
        return branch
    if raw in (None, ''):
        return None
    try:
        return Branch.objects.get(pk=int(raw))
    except (Branch.DoesNotExist, TypeError, ValueError):
        raise ApplicationError('Choose a valid branch.', 'branch')


class ApplicationLinkListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not has_perm(request.user, 'recruitment.view'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        qs = _links_for(request.user)
        if form_id := request.query_params.get('form'):
            try:
                qs = qs.filter(form_id=int(form_id))
            except (TypeError, ValueError):
                pass
        code = get_current_company_code()
        return success('Application links retrieved.', {
            'can_manage': has_perm(request.user, 'recruitment.edit'),
            'company_wide': _company_wide(request.user),
            'results': [_link_payload(link, code) for link in qs[:500]],
        })

    def post(self, request):
        if not has_perm(request.user, 'recruitment.edit'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        form = (ApplicationForm.objects.select_related('current_version')
                .filter(pk=request.data.get('form') or 0).first())
        if form is None:
            return error('Choose a form.', data={'field': 'form'})
        if not form.is_active or form.current_version_id is None:
            return error('Only an active, published form can be shared.', data={'field': 'form'})
        try:
            position = apps_svc.clean_position(request.data.get('position'))
            branch = _resolve_branch(request, request.data.get('branch'))
            expires_at = _parse_expiry(request.data.get('expires_at'))
            limit = _parse_limit(request.data.get('max_submissions'))
        except ApplicationError as exc:
            return _err(exc)
        link = ApplicationLink.objects.create(
            form=form, position=position, branch=branch, token=apps_svc.new_link_token(),
            expires_at=expires_at, max_submissions=limit, created_by=request.user)
        _audit(request, 'application_link_created', link.pk,
               {'form': form.pk, 'position': position, 'branch': branch.branch_name if branch else ''})
        link = ApplicationLink.objects.select_related('form', 'branch', 'created_by').get(pk=link.pk)
        return success('Application link created.', _link_payload(link, get_current_company_code()),
                       http_status=status.HTTP_201_CREATED)


class ApplicationLinkDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        if not has_perm(request.user, 'recruitment.view'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        link = _links_for(request.user).filter(pk=pk).first()
        if link is None:
            return error('Link not found.', http_status=status.HTTP_404_NOT_FOUND)
        return success('Application link retrieved.', _link_payload(link, get_current_company_code()))

    def patch(self, request, pk):
        if not has_perm(request.user, 'recruitment.edit'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
        link = _links_for(request.user).filter(pk=pk).first()
        if link is None:
            return error('Link not found.', http_status=status.HTTP_404_NOT_FOUND)
        changes, data = {}, request.data
        try:
            if 'position' in data:
                link.position = apps_svc.clean_position(data.get('position'))
                changes['position'] = link.position
            if 'expires_at' in data:
                link.expires_at = _parse_expiry(data.get('expires_at'))
                changes['expires_at'] = link.expires_at.isoformat() if link.expires_at else None
            if 'max_submissions' in data:
                link.max_submissions = _parse_limit(data.get('max_submissions'))
                changes['max_submissions'] = link.max_submissions
            if 'is_active' in data:
                link.is_active = apps_svc._bool(data.get('is_active'))
                changes['is_active'] = link.is_active
        except ApplicationError as exc:
            return _err(exc)
        if changes:
            link.save()
            _audit(request, 'application_link_updated', link.pk, changes)
        return success('Application link updated.', _link_payload(link, get_current_company_code()))


# ─── Submitted application (HR) ───────────────────────────────────────────────

def _accessible_application(request, pk):
    """(application, None) or (None, error_response). Missing and not-allowed look the same."""
    if not has_perm(request.user, 'recruitment.view'):
        return None, error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)
    candidate = Candidate.objects.select_related('branch').filter(pk=pk).first()
    if candidate is None or not _can_access_candidate(request.user, candidate):
        return None, error('Application not found.', http_status=status.HTTP_404_NOT_FOUND)
    application = (CandidateApplication.objects.select_related('form_version__form', 'link', 'link__branch')
                   .filter(candidate=candidate).first())
    if application is None:
        return None, error('Application not found.', http_status=status.HTTP_404_NOT_FOUND)
    return application, None


class CandidateApplicationView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        application, err = _accessible_application(request, pk)
        if err:
            return err
        version = application.form_version
        link = application.link
        return success('Application retrieved.', {
            'candidate': application.candidate_id,
            'form_name': version.form.name,
            'form_version': version.version,
            'position': link.position if link else '',
            'branch_name': link.branch.branch_name if link and link.branch else '',
            'submitted_at': application.submitted_at,
            'answers': apps_svc.display_answers(version.fields, application.answers),
            'has_resume': bool(application.resume),
            'resume_name': application.resume_name,
            'resume_type': application.resume_type,
        })


class CandidateApplicationResumeView(APIView):
    """Streams the resume through the API: the file lives in private storage and
    is only ever served to users who may open this candidate."""
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        application, err = _accessible_application(request, pk)
        if err:
            return err
        if not application.resume:
            return error('No resume was uploaded.', http_status=status.HTTP_404_NOT_FOUND)
        field = application.resume
        try:
            reader = getattr(field.storage, 'read_via_download_api', None)
            if reader:
                content = reader(field.name)
            else:
                with field.open('rb') as fh:
                    content = fh.read()
        except Exception:
            logger.warning('Could not read resume for candidate %s', pk, exc_info=True)
            return error('Could not load the resume. Please try again.', http_status=status.HTTP_502_BAD_GATEWAY)
        fmt = apps_svc.detect_resume_format(content[:8], io.BytesIO(content))
        if fmt is None:
            logger.warning('Stored resume for candidate %s is not a recognised document', pk)
            return error('Could not load the resume.', http_status=status.HTTP_502_BAD_GATEWAY)
        response = HttpResponse(content, content_type=apps_svc.RESUME_CONTENT_TYPES[fmt])
        # Word files always download; a PDF opens in the browser unless ?download=1.
        response['Content-Disposition'] = content_disposition_header(
            as_attachment=fmt != 'pdf' or request.query_params.get('download') == '1',
            filename=application.resume_name or f'resume.{fmt}')
        response['Cache-Control'] = 'private, no-store'
        response['X-Content-Type-Options'] = 'nosniff'
        _audit(request, 'candidate_resume_viewed', application.candidate_id, {})
        return response


# ─── Public application page (no login) ───────────────────────────────────────

_SUBMITTED_MESSAGE = 'Thank you for applying. We have received your application.'


def _client_for(company_code: str):
    """The active company with Recruitment enabled, or None (one answer for every failure)."""
    code = (company_code or '').strip()
    if not code or len(code) > 50:
        return None
    client = Client.objects.filter(company_code__iexact=code, is_active=True).first()
    if client is None or not client.has_module(MODULE_RECRUITMENT):
        return None
    return client


def _public_form_payload(link: ApplicationLink, request) -> dict:
    version = link.form.current_version
    company = Company.objects.first()
    logo_url = None
    if company and company.logo:
        try:
            logo_url = request.build_absolute_uri(company.logo.url)
        except Exception:
            logo_url = None
    return {
        'company': {'name': (company.trade_name or company.company_name) if company else '', 'logo_url': logo_url},
        'position': link.position,
        'branch_name': link.branch.branch_name if link.branch else '',
        'form': {
            'name': link.form.name,
            'description': link.form.description,
            'version': version.version,
            'fields': [apps_svc.public_field(f) for f in apps_svc.visible_fields(version.fields)],
        },
        'fill_token': apps_svc.issue_fill_token(link),
        'resume': {'max_bytes': apps_svc.RESUME_MAX_BYTES, 'accept': '.pdf,.doc,.docx'},
    }


def _closed_response(state: str):
    http = status.HTTP_404_NOT_FOUND if state == apps_svc.LINK_UNAVAILABLE else status.HTTP_410_GONE
    return error(apps_svc.LINK_MESSAGES[state], data={'code': f'link_{state}'}, http_status=http)


class PublicApplicationView(APIView):
    authentication_classes: list = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    parser_classes = [MultiPartParser, JSONParser]

    def get_throttles(self):
        # Reading the form is cheap; submitting creates records and sends email.
        self.throttle_scope = 'public_application' if self.request.method == 'POST' else 'public_read'
        return super().get_throttles()

    @staticmethod
    def _link(token: str):
        if not token or len(token) > 64:
            return None
        return (ApplicationLink.objects.select_related('form', 'form__current_version', 'branch')
                .filter(token=token).first())

    def get(self, request, company, token):
        client = _client_for(company)
        if client is None:
            return _closed_response(apps_svc.LINK_UNAVAILABLE)
        with client:
            link = self._link(token)
            state = apps_svc.link_state(link)
            if state != apps_svc.LINK_OK:
                return _closed_response(state)
            return success('Application form retrieved.', _public_form_payload(link, request))

    def post(self, request, company, token):
        client = _client_for(company)
        if client is None:
            return _closed_response(apps_svc.LINK_UNAVAILABLE)
        with client:
            return self._submit(request, token)

    def _submit(self, request, token):
        link = self._link(token)
        state = apps_svc.link_state(link)
        if state != apps_svc.LINK_OK:
            return _closed_response(state)

        data = request.data
        # Honeypot (a field people never see) or a form submitted faster than a
        # person could: answer as if it worked, store nothing.
        if str(data.get('website') or '').strip():
            logger.info('Public application honeypot triggered on link %s', link.pk)
            return success(_SUBMITTED_MESSAGE, {'submitted': True})
        age = apps_svc.fill_token_age(str(data.get('fill_token') or ''), link)
        if age is None:
            return error('This page has been open too long. Please review your answers and submit again.',
                         data={'code': 'form_expired', 'form': _public_form_payload(link, request)},
                         http_status=status.HTTP_409_CONFLICT)
        if age < apps_svc.min_fill_seconds():
            logger.info('Public application submitted too quickly on link %s', link.pk)
            return success(_SUBMITTED_MESSAGE, {'submitted': True})

        version = link.form.current_version
        if str(data.get('form_version') or '') != str(version.version):
            # The form was updated while the candidate was filling it in: send the
            # new form back; the page keeps every answer whose field still exists.
            return error('This form was updated while you were filling it in. '
                         'Please review the highlighted form and submit again.',
                         data={'code': 'form_updated', 'form': _public_form_payload(link, request)},
                         http_status=status.HTTP_409_CONFLICT)

        resume = request.FILES.get('resume')
        try:
            answers, resume_format = apps_svc.clean_answers(
                version.fields, apps_svc.parse_answers(data.get('answers')), resume)
        except ApplicationError as exc:
            return _err(exc)

        try:
            result, candidate = apps_svc.submit_application(
                link=link, version=version, answers=answers, resume_upload=resume,
                resume_format=resume_format, ip_address=get_client_ip(request))
        except apps_svc.LinkClosedDuringSubmit:
            link = self._link(token)
            state = apps_svc.link_state(link)
            if state == apps_svc.LINK_OK:
                return error('This form was updated while you were filling it in. '
                             'Please review the highlighted form and submit again.',
                             data={'code': 'form_updated', 'form': _public_form_payload(link, request)},
                             http_status=status.HTTP_409_CONFLICT)
            return _closed_response(state)

        position = link.position
        transaction.on_commit(lambda: apps_svc.notify_application(candidate.pk, result, position))
        logger.info('Public application on link %s: %s', link.pk, result)
        return success(_SUBMITTED_MESSAGE, {'submitted': True})
