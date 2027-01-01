"""A colleague's birthday wish: one person sends a short message to another, who gets it as an in-app notification."""
from __future__ import annotations

import logging
from datetime import date, timedelta

from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from core.responses import error, first_error, success

from .models import Notification
from .signals import _notify

logger = logging.getLogger(__name__)

# A wish can go out this many days before the birthday and this many days after it.
DAYS_BEFORE = 7
DAYS_AFTER = 3
MAX_MESSAGE_LENGTH = 300
REFERENCE_PREFIX = 'wish:'


def _birthday_near(date_of_birth: date, today: date) -> date:
    """The birthday occurrence closest to the window around today (a 29 Feb birthday falls on 28 Feb in other years)."""
    def in_year(year: int) -> date:
        try:
            return date(year, date_of_birth.month, date_of_birth.day)
        except ValueError:
            return date(year, 2, 28)
    candidates = [in_year(today.year - 1), in_year(today.year), in_year(today.year + 1)]
    return min(candidates, key=lambda day: abs((day - today).days))


def wish_window_date(date_of_birth: date | None, today: date) -> date | None:
    """The birthday date a wish would be for, or None when it is not time to send one."""
    if not date_of_birth:
        return None
    occurrence = _birthday_near(date_of_birth, today)
    return occurrence if -DAYS_AFTER <= (occurrence - today).days <= DAYS_BEFORE else None


class BirthdayWishSerializer(serializers.Serializer):
    employee_id = serializers.CharField(max_length=50)
    message = serializers.CharField(max_length=MAX_MESSAGE_LENGTH, required=False, allow_blank=True, default='')

    def validate_message(self, value: str) -> str:
        return ' '.join(value.split())   # plain text on one line; the bell shows it as text, never as HTML


class BirthdayWishView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        """The wishes this person has already sent: [{employee_id, date}], so the dashboard can show them as sent."""
        rows = (
            Notification.objects
            .filter(created_by=request.user, notification_type='birthday', reference_id__startswith=REFERENCE_PREFIX)
            .exclude(user=request.user)
            .values_list('user__employee_id', 'reference_id')
        )
        sent = [{'employee_id': employee_id, 'date': reference[len(REFERENCE_PREFIX):]} for employee_id, reference in rows]
        return success('Sent wishes retrieved.', {'sent': sent})

    def post(self, request):
        from apps.accounts.models import BirthdaySettings, User

        serializer = BirthdayWishSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors), http_status=status.HTTP_400_BAD_REQUEST)
        if not BirthdaySettings.get().is_enabled:
            return error('Birthday wishes are switched off.', http_status=status.HTTP_403_FORBIDDEN)

        recipient = (
            User.objects.select_related('profile')
            .filter(employee_id=serializer.validated_data['employee_id'], is_active=True, login_disabled=False).first()
        )
        if recipient is None:
            return error('Employee not found.', http_status=status.HTTP_404_NOT_FOUND)
        if recipient.pk == request.user.pk:
            return error('You cannot send a birthday wish to yourself.', http_status=status.HTTP_400_BAD_REQUEST)

        profile = getattr(recipient, 'profile', None)
        birthday = wish_window_date(profile.date_of_birth if profile else None, timezone.localdate())
        if birthday is None:
            return error(f'Wishes can be sent from {DAYS_BEFORE} days before the birthday.', http_status=status.HTTP_400_BAD_REQUEST)

        reference = f'{REFERENCE_PREFIX}{birthday.isoformat()}'
        already_sent = Notification.objects.filter(
            user=recipient, created_by=request.user, notification_type='birthday', reference_id=reference,
        ).exists()
        if already_sent:
            return success('You have already sent your wishes.', {'already_sent': True})

        sender_name = request.user.full_name or request.user.email
        first_name = (recipient.full_name or '').split(' ')[0] or 'there'
        text = serializer.validated_data['message'] or f'Happy Birthday, {first_name}! Wishing you a wonderful year ahead.'
        _notify(recipient, f'🎂 {sender_name} wished you a happy birthday', text, 'birthday', 'birthday', reference, request.user)
        logger.info('Birthday wish sent for %s', birthday.isoformat())
        return success('Your birthday wish has been sent.', {'already_sent': False}, http_status=status.HTTP_201_CREATED)
