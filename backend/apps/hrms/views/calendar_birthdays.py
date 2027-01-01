"""Birthdays for one month of the Team calendar: names and dates only, so any signed-in employee can see who is celebrating."""
from __future__ import annotations

import calendar
from datetime import date

from django.db.models.functions import ExtractMonth
from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from core.permissions import HasCompletedOnboardingStatus
from core.person_photos import photo_url_of
from core.responses import error, success


def _in_year(year: int, month: int, day: int) -> date:
    """The birthday in `year`; a 29 February birthday falls on 28 February in other years."""
    return date(year, month, min(day, calendar.monthrange(year, month)[1]))


class LeaveCalendarBirthdaysView(APIView):
    permission_classes = [IsAuthenticated, HasCompletedOnboardingStatus]

    def get(self, request):
        from apps.accounts.models import BirthdaySettings, EmployeeProfile

        try:
            year = int(request.query_params.get('year', timezone.localdate().year))
            month = int(request.query_params.get('month', timezone.localdate().month))
        except (TypeError, ValueError):
            return error('year and month must be whole numbers.')
        if not 1 <= month <= 12:
            return error('month must be between 1 and 12.')
        if not BirthdaySettings.get().is_enabled:
            return success('Birthdays retrieved.', [])

        profiles = (
            EmployeeProfile.objects.select_related('user')
            .filter(date_of_birth__isnull=False, user__is_active=True, user__login_disabled=False)
            .annotate(birth_month=ExtractMonth('date_of_birth'))
            .filter(birth_month=month)
        )
        people = [
            {
                'employee_id': profile.user.employee_id or '',
                'full_name': profile.user.full_name or profile.user.email,
                'profile_photo_url': photo_url_of(profile.user, request),
                'date': _in_year(year, month, profile.date_of_birth.day).isoformat(),
            }
            for profile in profiles
        ]
        return success('Birthdays retrieved.', sorted(people, key=lambda person: (person['date'], person['full_name'])))
