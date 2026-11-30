"""Salary components: list (search, type, active filter), create, read, change, delete.

A code that any structure (draft, submitted or cancelled) or another component's formula uses can be neither renamed nor
deleted, and one used by a submitted structure cannot be switched off; the refusal lists where it is used."""
from __future__ import annotations

from django.db.models import Q
from django.shortcuts import get_object_or_404

from apps.payroll.models_pay_component import PayComponent
from apps.payroll.serializers_masters import ComponentSerializer
from apps.payroll.services_salary_masters import audit, usage_problem
from apps.payroll.views.setup.shared import SetupView, invalid, page_of
from core.responses import error, success


class ComponentListView(SetupView):
    def get(self, request):
        components = PayComponent.objects.all().order_by('display_order', 'code')
        query = (request.query_params.get('q') or '').strip()
        if query:
            components = components.filter(Q(code__icontains=query) | Q(name__icontains=query))
        if request.query_params.get('type'):
            components = components.filter(category=request.query_params['type'])
        if request.query_params.get('active') in ('true', 'false'):
            components = components.filter(is_active=request.query_params['active'] == 'true')
        return page_of(request, components, ComponentSerializer, 'Salary components retrieved.')

    def post(self, request):
        serializer = ComponentSerializer(data=request.data)
        if not serializer.is_valid():
            return invalid(serializer)
        component = serializer.save(status=PayComponent.STATUS_PUBLISHED)
        audit(request.user, 'salary_component_created', component, {'code': component.code})
        return success('Salary component created.', data=ComponentSerializer(component).data, http_status=201)


class ComponentDetailView(SetupView):
    def get(self, request, pk):
        return success('Salary component retrieved.', data=ComponentSerializer(get_object_or_404(PayComponent, pk=pk)).data)

    def patch(self, request, pk):
        component = get_object_or_404(PayComponent, pk=pk)
        serializer = ComponentSerializer(component, data=request.data, partial=True)
        if not serializer.is_valid():
            return invalid(serializer)
        component = serializer.save()
        audit(request.user, 'salary_component_changed', component, {'code': component.code, 'fields': sorted(request.data.keys())})
        return success('Salary component saved.', data=ComponentSerializer(component).data)

    def delete(self, request, pk):
        component = get_object_or_404(PayComponent, pk=pk)
        problem = usage_problem(component.code, 'deleted')
        if problem:
            return error(problem, data={'abbreviation': problem})
        audit(request.user, 'salary_component_deleted', component, {'code': component.code})
        component.delete()
        return success('Salary component deleted.')
