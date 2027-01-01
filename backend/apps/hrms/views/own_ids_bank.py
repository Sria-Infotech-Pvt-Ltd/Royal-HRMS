"""The employee's own government IDs and bank details (services_own_ids_bank)."""
from __future__ import annotations

import logging

from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.accounts.throttles import OwnDetailsRateThrottle
from core.permissions import HasCompletedOnboardingStatus
from core.responses import error, first_error, get_client_ip, success

from ..services_own_ids_bank import EDITABLE, OwnDetailsError, save_own_details

logger = logging.getLogger(__name__)

_LONGEST_TYPED = 60   # a number typed with spaces is longer than the number itself; the exact rule of each field is checked later

OwnIdsAndBankSerializer = type('OwnIdsAndBankSerializer', (serializers.Serializer,), {
    key: serializers.CharField(required=False, allow_blank=True, max_length=max(spec.max_length, _LONGEST_TYPED))
    for key, spec in EDITABLE.items()
})


class MyIdsAndBankView(APIView):
    """PATCH /employees/me/ids-bank/. Always the signed-in person's own record: no employee is ever taken from the request."""
    permission_classes = [IsAuthenticated, HasCompletedOnboardingStatus]
    throttle_classes = [OwnDetailsRateThrottle]

    def patch(self, request):
        if not request.user.employee_id:
            return error('This account has no employee record.')
        if not isinstance(request.data, dict) or not request.data or set(request.data) - set(EDITABLE):
            return error('Send at least one government ID or bank detail, and nothing else.')
        serializer = OwnIdsAndBankSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors), data=serializer.errors)
        try:
            saved = save_own_details(request.user, dict(serializer.validated_data), get_client_ip(request))
        except OwnDetailsError as exc:
            return error(exc.message, data=exc.errors or None)
        logger.info('Own IDs/bank changed by %s: %d fields', request.user.pk, len(saved))
        return success('Your details were saved.', {'saved': saved})
