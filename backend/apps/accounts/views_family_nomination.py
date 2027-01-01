"""
Family members and EPF nominees — two more genuinely unbounded add/remove
lists (same "bespoke onboarding step" family as Education/Experience in
views_education_experience.py, pulled out of the generic
OnboardingFieldConfig/_save_profile_step system for the same reason: neither
fits "one config row = one flat scalar value").

A nominee's name/relationship come from the employee's own FamilyMember list
(FK, not re-typed) — matching the mockup's own "pick from family" UX.

Shares: a scheme's total must be exactly 100% (services_family_nomination.py).
The screens save both lists at once (views_family_nomination_save.py), which
enforces it. The one-row endpoints here, used while onboarding is being filled
in, refuse a total above 100% and leave "exactly 100%" to the submit step; for
an employee whose onboarding is complete they refuse any other total too.

Self-service locks once onboarding_status is COMPLETE, same convention as
views_education_experience.py; HR-on-behalf has no such lock.
"""
from __future__ import annotations

import datetime
import logging

from django.db import transaction
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from core.responses import error, success

from apps.accounts.models import EPFNominee, FamilyMember, User
from apps.accounts.services_family_nomination import change_problem, saved_totals, share_value

logger = logging.getLogger(__name__)

_SELF_LOCKED_MSG = 'Family/nomination details can no longer be edited here once onboarding is complete.'


def _self_locked(user: 'User') -> bool:
    return user.onboarding_status == User.ONBOARDING_COMPLETE


def _saved_or_undone(target_user: 'User', write):
    """Run one single-row save and keep it only when the stored nominee shares are still allowed.

    `write` returns (record, error_message). Undone when a scheme would go above 100%, or, once onboarding is complete, when
    it would be anything other than exactly 100%."""
    with transaction.atomic():
        before = saved_totals(target_user)
        record, problem = write()
        if not problem:
            problem = change_problem(before, saved_totals(target_user), is_partial=not _self_locked(target_user))
        if problem:
            transaction.set_rollback(True)
            return None, problem
    return record, None


# ─── Family members ─────────────────────────────────────────────────────────

_VALID_RELATIONSHIPS = {key for key, _ in FamilyMember.RELATIONSHIP_CHOICES}
_VALID_GENDERS = {key for key, _ in FamilyMember.GENDER_CHOICES}


def family_dict(r: 'FamilyMember') -> dict:
    return {
        'id':             str(r.pk),
        'name':           r.name,
        'relationship':   r.relationship,
        'date_of_birth':  str(r.date_of_birth) if r.date_of_birth else '',
        'gender':         r.gender,
        'blood_group':    r.blood_group,
        'is_dependent':   r.is_dependent,
        'order':          r.order,
    }


_TEXT_LABELS = {'name': 'Name', 'relationship': 'Relationship', 'gender': 'Gender', 'blood_group': 'Blood group',
                'family_member': 'Nominee', 'scheme': 'Nomination scheme'}


def _input_problem(data: dict, *text_fields: str) -> str | None:
    """A readable message when a text field arrived as a list / number / object, or the date of birth is not a real date.

    Without this a request like {"name": ["a"]} reached .strip() on a list and the caller got "An unexpected error occurred"."""
    for field in text_fields:
        value = data.get(field)
        if value is not None and not isinstance(value, str):
            return f'{_TEXT_LABELS[field]} must be text.'
    born = data.get('date_of_birth')
    if born not in (None, ''):
        try:
            datetime.date.fromisoformat(str(born))
        except ValueError:
            return 'Date of birth must be a real date in the form YYYY-MM-DD.'
    return None


def add_family_member(target_user: 'User', data: dict):
    """Returns (record, None) or (None, error_message)."""
    problem = _input_problem(data, 'name', 'relationship', 'gender', 'blood_group')
    if problem:
        return None, problem
    name = (data.get('name') or '').strip()
    if not name:
        return None, 'Name is required.'
    relationship = (data.get('relationship') or '').strip()
    if relationship and relationship not in _VALID_RELATIONSHIPS:
        return None, f'"{relationship}" is not a valid relationship.'
    gender = (data.get('gender') or '').strip()
    if gender and gender not in _VALID_GENDERS:
        return None, f'"{gender}" is not a valid gender.'
    max_order = FamilyMember.objects.filter(employee=target_user).count()
    record = FamilyMember.objects.create(
        employee=target_user,
        name=name,
        relationship=relationship,
        date_of_birth=data.get('date_of_birth') or None,
        gender=gender,
        blood_group=(data.get('blood_group') or '').strip(),
        is_dependent=bool(data.get('is_dependent')),
        order=max_order,
    )
    return record, None


def update_family_member(target_user: 'User', pk: str, data: dict):
    """Returns (record, None), (None, 'not_found'), or (None, error_message)."""
    record = FamilyMember.objects.filter(pk=pk, employee=target_user).first()
    if not record:
        return None, 'not_found'
    problem = _input_problem(data, 'name', 'relationship', 'gender', 'blood_group')
    if problem:
        return None, problem
    if 'name' in data and not (data.get('name') or '').strip():
        return None, 'Name is required.'
    if 'relationship' in data:
        relationship = (data.get('relationship') or '').strip()
        if relationship and relationship not in _VALID_RELATIONSHIPS:
            return None, f'"{relationship}" is not a valid relationship.'
    if 'gender' in data:
        gender = (data.get('gender') or '').strip()
        if gender and gender not in _VALID_GENDERS:
            return None, f'"{gender}" is not a valid gender.'
    for field in ('name', 'relationship', 'gender', 'blood_group'):
        if field in data:
            setattr(record, field, (data.get(field) or '').strip())
    if 'date_of_birth' in data:
        record.date_of_birth = data.get('date_of_birth') or None
    if 'is_dependent' in data:
        record.is_dependent = bool(data.get('is_dependent'))
    record.save()
    return record, None


def delete_family_member(target_user: 'User', pk: str):
    """(True, None), (None, 'not_found') or (None, error_message)."""
    record = FamilyMember.objects.filter(pk=pk, employee=target_user).first()
    if not record:
        return None, 'not_found'
    record.delete()  # cascades to any EPFNominee rows pointing at this member
    return True, None


class FamilyMemberListView(APIView):
    """GET/POST /onboarding/family/"""
    permission_classes = [IsAuthenticated]

    def get(self, request: Request) -> Response:
        records = FamilyMember.objects.filter(employee=request.user)
        return success('Family members retrieved.', data=[family_dict(r) for r in records])

    def post(self, request: Request) -> Response:
        if _self_locked(request.user):
            return error(_SELF_LOCKED_MSG, http_status=status.HTTP_403_FORBIDDEN)
        record, err = add_family_member(request.user, request.data)
        if err:
            return error(err)
        return success('Family member added.', data=family_dict(record), http_status=status.HTTP_201_CREATED)


class FamilyMemberDetailView(APIView):
    """PATCH/DELETE /onboarding/family/<id>/"""
    permission_classes = [IsAuthenticated]

    def patch(self, request: Request, pk: str) -> Response:
        if _self_locked(request.user):
            return error(_SELF_LOCKED_MSG, http_status=status.HTTP_403_FORBIDDEN)
        record, err = update_family_member(request.user, pk, request.data)
        if err == 'not_found':
            return error('Family member not found.', http_status=status.HTTP_404_NOT_FOUND)
        if err:
            return error(err)
        return success('Family member updated.', data=family_dict(record))

    def delete(self, request: Request, pk: str) -> Response:
        if _self_locked(request.user):
            return error(_SELF_LOCKED_MSG, http_status=status.HTTP_403_FORBIDDEN)
        _, err = _saved_or_undone(request.user, lambda: delete_family_member(request.user, pk))
        if err == 'not_found':
            return error('Family member not found.', http_status=status.HTTP_404_NOT_FOUND)
        if err:
            return error(err)
        return success('Family member removed.')


class HREmployeeFamilyMemberListView(APIView):
    """GET/POST /onboarding/employees/<user_id>/family/"""
    permission_classes = [IsAuthenticated]

    def get(self, request: Request, user_id: str) -> Response:
        from apps.accounts.views_onboarding_hr import _resolve_onboarding_target
        target, err = _resolve_onboarding_target(request, user_id)
        if err:
            return err
        records = FamilyMember.objects.filter(employee=target)
        return success('Family members retrieved.', data=[family_dict(r) for r in records])

    def post(self, request: Request, user_id: str) -> Response:
        from apps.accounts.views_onboarding_hr import _audit_hr_onboarding, _resolve_onboarding_target
        target, err = _resolve_onboarding_target(request, user_id)
        if err:
            return err
        record, save_err = add_family_member(target, request.data)
        if save_err:
            return error(save_err)
        _audit_hr_onboarding(request, target, 'onboarding_family_member_added_by_hr', {})
        return success('Family member added.', data=family_dict(record), http_status=status.HTTP_201_CREATED)


class HREmployeeFamilyMemberDetailView(APIView):
    """PATCH/DELETE /onboarding/employees/<user_id>/family/<pk>/"""
    permission_classes = [IsAuthenticated]

    def patch(self, request: Request, user_id: str, pk: str) -> Response:
        from apps.accounts.views_onboarding_hr import _audit_hr_onboarding, _resolve_onboarding_target
        target, err = _resolve_onboarding_target(request, user_id)
        if err:
            return err
        record, save_err = update_family_member(target, pk, request.data)
        if save_err == 'not_found':
            return error('Family member not found.', http_status=status.HTTP_404_NOT_FOUND)
        if save_err:
            return error(save_err)
        _audit_hr_onboarding(request, target, 'onboarding_family_member_updated_by_hr', {})
        return success('Family member updated.', data=family_dict(record))

    def delete(self, request: Request, user_id: str, pk: str) -> Response:
        from apps.accounts.views_onboarding_hr import _audit_hr_onboarding, _resolve_onboarding_target
        target, err = _resolve_onboarding_target(request, user_id)
        if err:
            return err
        _, delete_err = _saved_or_undone(target, lambda: delete_family_member(target, pk))
        if delete_err == 'not_found':
            return error('Family member not found.', http_status=status.HTTP_404_NOT_FOUND)
        if delete_err:
            return error(delete_err)
        _audit_hr_onboarding(request, target, 'onboarding_family_member_removed_by_hr', {})
        return success('Family member removed.')


# ─── EPF nominees ────────────────────────────────────────────────────────────

_VALID_SCHEMES = {key for key, _ in EPFNominee.SCHEME_CHOICES}


def nominee_dict(r: 'EPFNominee') -> dict:
    return {
        'id':               str(r.pk),
        'family_member':    str(r.family_member_id),
        'family_member_name': r.family_member.name,
        'relationship':     r.family_member.relationship,
        'scheme':           r.scheme,
        'share_percentage': r.share_percentage,
        'order':            r.order,
    }


def add_nominee(target_user: 'User', data: dict):
    """Returns (record, None) or (None, error_message)."""
    problem = _input_problem({**data, 'date_of_birth': None}, 'family_member', 'scheme')
    if problem:
        return None, problem
    family_member_id = (data.get('family_member') or '').strip()
    if not family_member_id:
        return None, 'A nominee must be selected from the family list.'
    family_member = FamilyMember.objects.filter(pk=family_member_id, employee=target_user).first()
    if not family_member:
        return None, 'That family member was not found for this employee.'
    scheme = (data.get('scheme') or 'epf_eps').strip()
    if scheme not in _VALID_SCHEMES:
        return None, f'"{scheme}" is not a valid nomination scheme.'
    share, problem = share_value(data.get('share_percentage'))
    if problem:
        return None, problem
    max_order = EPFNominee.objects.filter(employee=target_user).count()
    record = EPFNominee.objects.create(
        employee=target_user, family_member=family_member,
        scheme=scheme, share_percentage=share, order=max_order,
    )
    return record, None


def update_nominee(target_user: 'User', pk: str, data: dict):
    """Returns (record, None), (None, 'not_found'), or (None, error_message)."""
    record = EPFNominee.objects.filter(pk=pk, employee=target_user).first()
    if not record:
        return None, 'not_found'
    if 'family_member' in data:
        family_member = FamilyMember.objects.filter(pk=data.get('family_member'), employee=target_user).first()
        if not family_member:
            return None, 'That family member was not found for this employee.'
        record.family_member = family_member
    if 'scheme' in data:
        scheme = (data.get('scheme') or '').strip()
        if scheme not in _VALID_SCHEMES:
            return None, f'"{scheme}" is not a valid nomination scheme.'
        record.scheme = scheme
    if 'share_percentage' in data:
        share, problem = share_value(data.get('share_percentage'))
        if problem:
            return None, problem
        record.share_percentage = share
    record.save()
    return record, None


def delete_nominee(target_user: 'User', pk: str):
    """(True, None), (None, 'not_found') or (None, error_message)."""
    record = EPFNominee.objects.filter(pk=pk, employee=target_user).first()
    if not record:
        return None, 'not_found'
    record.delete()
    return True, None


class NomineeListView(APIView):
    """GET/POST /onboarding/nominees/"""
    permission_classes = [IsAuthenticated]

    def get(self, request: Request) -> Response:
        records = EPFNominee.objects.filter(employee=request.user).select_related('family_member')
        return success('Nominees retrieved.', data=[nominee_dict(r) for r in records])

    def post(self, request: Request) -> Response:
        if _self_locked(request.user):
            return error(_SELF_LOCKED_MSG, http_status=status.HTTP_403_FORBIDDEN)
        record, err = _saved_or_undone(request.user, lambda: add_nominee(request.user, request.data))
        if err:
            return error(err)
        return success('Nominee added.', data=nominee_dict(record), http_status=status.HTTP_201_CREATED)


class NomineeDetailView(APIView):
    """PATCH/DELETE /onboarding/nominees/<id>/"""
    permission_classes = [IsAuthenticated]

    def patch(self, request: Request, pk: str) -> Response:
        if _self_locked(request.user):
            return error(_SELF_LOCKED_MSG, http_status=status.HTTP_403_FORBIDDEN)
        record, err = _saved_or_undone(request.user, lambda: update_nominee(request.user, pk, request.data))
        if err == 'not_found':
            return error('Nominee not found.', http_status=status.HTTP_404_NOT_FOUND)
        if err:
            return error(err)
        return success('Nominee updated.', data=nominee_dict(record))

    def delete(self, request: Request, pk: str) -> Response:
        if _self_locked(request.user):
            return error(_SELF_LOCKED_MSG, http_status=status.HTTP_403_FORBIDDEN)
        _, err = _saved_or_undone(request.user, lambda: delete_nominee(request.user, pk))
        if err == 'not_found':
            return error('Nominee not found.', http_status=status.HTTP_404_NOT_FOUND)
        if err:
            return error(err)
        return success('Nominee removed.')


class HREmployeeNomineeListView(APIView):
    """GET/POST /onboarding/employees/<user_id>/nominees/"""
    permission_classes = [IsAuthenticated]

    def get(self, request: Request, user_id: str) -> Response:
        from apps.accounts.views_onboarding_hr import _resolve_onboarding_target
        target, err = _resolve_onboarding_target(request, user_id)
        if err:
            return err
        records = EPFNominee.objects.filter(employee=target).select_related('family_member')
        return success('Nominees retrieved.', data=[nominee_dict(r) for r in records])

    def post(self, request: Request, user_id: str) -> Response:
        from apps.accounts.views_onboarding_hr import _audit_hr_onboarding, _resolve_onboarding_target
        target, err = _resolve_onboarding_target(request, user_id)
        if err:
            return err
        record, save_err = _saved_or_undone(target, lambda: add_nominee(target, request.data))
        if save_err:
            return error(save_err)
        _audit_hr_onboarding(request, target, 'onboarding_nominee_added_by_hr', {})
        return success('Nominee added.', data=nominee_dict(record), http_status=status.HTTP_201_CREATED)


class HREmployeeNomineeDetailView(APIView):
    """PATCH/DELETE /onboarding/employees/<user_id>/nominees/<pk>/"""
    permission_classes = [IsAuthenticated]

    def patch(self, request: Request, user_id: str, pk: str) -> Response:
        from apps.accounts.views_onboarding_hr import _audit_hr_onboarding, _resolve_onboarding_target
        target, err = _resolve_onboarding_target(request, user_id)
        if err:
            return err
        record, save_err = _saved_or_undone(target, lambda: update_nominee(target, pk, request.data))
        if save_err == 'not_found':
            return error('Nominee not found.', http_status=status.HTTP_404_NOT_FOUND)
        if save_err:
            return error(save_err)
        _audit_hr_onboarding(request, target, 'onboarding_nominee_updated_by_hr', {})
        return success('Nominee updated.', data=nominee_dict(record))

    def delete(self, request: Request, user_id: str, pk: str) -> Response:
        from apps.accounts.views_onboarding_hr import _audit_hr_onboarding, _resolve_onboarding_target
        target, err = _resolve_onboarding_target(request, user_id)
        if err:
            return err
        _, delete_err = _saved_or_undone(target, lambda: delete_nominee(target, pk))
        if delete_err == 'not_found':
            return error('Nominee not found.', http_status=status.HTTP_404_NOT_FOUND)
        if delete_err:
            return error(delete_err)
        _audit_hr_onboarding(request, target, 'onboarding_nominee_removed_by_hr', {})
        return success('Nominee removed.')
