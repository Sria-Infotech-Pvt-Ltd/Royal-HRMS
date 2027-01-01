"""
Saving the whole Family & nomination section at once, so the "exactly 100%" rule is checked on what is actually stored.

  PUT /onboarding/family-nomination/                          the signed-in person, until their onboarding is complete;
  PUT /onboarding/employees/<user_id>/family-nomination/      HR for an employee (onboarding.edit, same scope as the lists).

Body: {"family": [...], "nominees": [...]}: the same rows the single endpoints take, each with the id the screen uses.
"""
from __future__ import annotations

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import EPFNominee, FamilyMember, User
from apps.accounts.services_family_nomination import NominationError, replace_family_and_nominees
from core.responses import error, success


def _payload(employee: User) -> dict:
    from apps.accounts.views_family_nomination import family_dict, nominee_dict

    return {
        'family': [family_dict(row) for row in FamilyMember.objects.filter(employee=employee)],
        'nominees': [nominee_dict(row) for row in EPFNominee.objects.filter(employee=employee).select_related('family_member')],
    }


def _save(employee: User, data) -> tuple[dict | None, str | None]:
    try:
        replace_family_and_nominees(employee, data.get('family'), data.get('nominees'))
    except NominationError as exc:
        return None, str(exc)
    return _payload(employee), None


class FamilyNominationView(APIView):
    permission_classes = [IsAuthenticated]

    def put(self, request: Request) -> Response:
        from apps.accounts.views_family_nomination import _SELF_LOCKED_MSG, _self_locked

        if _self_locked(request.user):
            return error(_SELF_LOCKED_MSG, http_status=status.HTTP_403_FORBIDDEN)
        saved, problem = _save(request.user, request.data)
        return error(problem) if problem else success('Family and nomination saved.', data=saved)


class HREmployeeFamilyNominationView(APIView):
    permission_classes = [IsAuthenticated]

    def put(self, request: Request, user_id: str) -> Response:
        from apps.accounts.views_onboarding_hr import _audit_hr_onboarding, _resolve_onboarding_target

        target, refused = _resolve_onboarding_target(request, user_id)
        if refused:
            return refused
        saved, problem = _save(target, request.data)
        if problem:
            return error(problem)
        _audit_hr_onboarding(request, target, 'onboarding_family_nomination_saved_by_hr',
                             {'family_members': len(saved['family']), 'nominees': len(saved['nominees'])})
        return success('Family and nomination saved.', data=saved)
