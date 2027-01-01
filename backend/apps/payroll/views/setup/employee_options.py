"""The employees a payroll screen can pick (assignments, slips, additional salary): code and name only. It needs payroll.view, so a Payroll
Admin does not also need access to the HR employee directory just to choose a person."""
from __future__ import annotations

from rest_framework import serializers

from core.employee_order import employee_id_order
from apps.accounts.models import User
from apps.payroll.views.setup.shared import SetupView, page_of


class EmployeeOptionSerializer(serializers.ModelSerializer):
    uuid = serializers.UUIDField(source='pk', read_only=True)

    class Meta:
        model = User
        fields = ['uuid', 'employee_id', 'full_name']


class EmployeeOptionsView(SetupView):
    def get(self, request):
        people = User.objects.filter(is_active=True, login_disabled=False).exclude(employee_id='')
        search = (request.query_params.get('q') or '').strip()
        if search:
            people = people.filter(employee_id__icontains=search) | people.filter(full_name__icontains=search)
        return page_of(request, people.order_by(*employee_id_order()), EmployeeOptionSerializer, 'Employees retrieved.')
