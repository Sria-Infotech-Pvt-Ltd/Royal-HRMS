"""GET /org-structure/designations/: the designations rules can be limited to (Leave Policy > Eligibility)."""
from __future__ import annotations

from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.accounts.services_job_grades import designations
from core.permissions import has_perm
from core.responses import error, success


class DesignationListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not has_perm(request.user, 'org_chart.view'):
            return error('You do not have permission to view this.', http_status=403)
        return success('Designations retrieved.', data=designations())
