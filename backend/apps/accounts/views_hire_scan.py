"""
"Scan & fill" of the Hire wizard: fill in the draft from a document (views_document_reading describes the four actions), and show one
of the draft's hidden numbers in full (POST /hire-actions/<id>/reveal-sensitive/ {fields}), which is written to the audit log.

A draft belongs to the person who started it; somebody else reaches it only within their own branch.
"""
from __future__ import annotations

from rest_framework import status

from apps.accounts.models import HireAction
from apps.accounts.services_document_reading import Subject, audit
from apps.accounts.services_draft_secrets import SECRET_FIELDS, open_draft
from apps.accounts.views_document_reading import DENIED, ReadingActions, ReadingApply, ReadingConsent, SubjectView
from apps.accounts.views_hire import _hire_action_dict
from core.access import is_full_access
from core.permissions import has_perm
from core.responses import error, get_client_ip, success


def may_open_draft(user, action: HireAction) -> bool:
    branch = str((action.draft_data or {}).get('branch') or '').strip()
    is_same_branch = bool(branch) and branch == (user.branch or '').strip()
    return action.created_by_id == user.pk or is_same_branch or is_full_access(user) or has_perm(user, 'settings.edit')


class DraftSubject:
    permission = 'employees.create'

    def find_subject(self, request, key) -> Subject | None:
        action = HireAction.objects.select_related('position', 'position__org_unit').filter(pk=key, status=HireAction.STATUS_DRAFT).first()
        return Subject(hire_action=action) if action and may_open_draft(request.user, action) else None


class HireDocumentReadingView(DraftSubject, ReadingActions):
    pass


class HireDocumentReadingApplyView(DraftSubject, ReadingApply):
    def record(self, request, subject: Subject) -> dict:
        return _hire_action_dict(subject.hire_action, request)


class HireDocumentConsentView(DraftSubject, ReadingConsent):
    pass


class HireRevealSensitiveView(DraftSubject, SubjectView):
    def post(self, request, key):
        if not has_perm(request.user, 'employees.view_sensitive'):
            return error(DENIED, http_status=status.HTTP_403_FORBIDDEN)
        return self.with_subject(request, key, self._reveal)

    def _reveal(self, request, subject: Subject):
        asked = request.data.get('fields')
        fields = sorted(SECRET_FIELDS & {field for field in asked if isinstance(field, str)}) if isinstance(asked, list) else []
        if not fields:
            return error('No valid fields requested.')
        values = open_draft(subject.hire_action.draft_data)
        audit(subject, request.user, 'sensitive_reveal', {
            'fields': fields, 'record': 'hire draft', 'user_agent': request.META.get('HTTP_USER_AGENT', '')[:200],
        }, get_client_ip(request))
        response = success('Sensitive fields revealed.', data={field: str(values.get(field) or '') for field in fields})
        response['Cache-Control'] = 'no-store'
        return response
