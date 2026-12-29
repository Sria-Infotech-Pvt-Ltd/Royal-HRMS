"""Employee Directory with chosen columns, filters on any permitted field, and saved views.

GET    /employees/directory/fields/       the fields this person may use: columns, filter operators, dropdown choices
POST   /employees/directory/              one page: {columns, toolbar, filters, sort, page, page_size}
GET    /employees/directory/views/        their saved views
POST   /employees/directory/views/        {name, config, is_default}
PATCH  /employees/directory/views/<id>/   any of name, config, is_default
DELETE /employees/directory/views/<id>/

All need employees.view. The list is a POST because its filters can hold names, emails and dates of birth, which must not end
up in URLs and access logs. It changes nothing.
"""
from __future__ import annotations

from django.core.paginator import Paginator
from rest_framework import serializers
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.views import APIView

from apps.accounts.models import EmployeeDirectoryView
from apps.accounts.services_directory import DirectoryRequest, employees_for, field_catalogue, parse_columns, table_rows
from apps.accounts.services_directory_filters import DirectoryQueryError
from apps.accounts.services_directory_views import save_view, view_payload
from apps.accounts.services_employee_export_fields import permitted_fields
from core.permissions import has_perm
from core.responses import error, first_error, success

MAX_PAGE_SIZE = 50


class CanViewEmployees(BasePermission):
    message = 'You do not have permission to view the employee directory.'

    def has_permission(self, request, view) -> bool:
        return has_perm(request.user, 'employees.view')


class DirectoryPageSerializer(serializers.Serializer):
    """The size of the answer; columns, filters and sort are checked against the field list (services_directory)."""
    page = serializers.IntegerField(min_value=1, max_value=100_000, default=1)
    page_size = serializers.IntegerField(min_value=1, max_value=MAX_PAGE_SIZE, default=20)


class _DirectoryAPIView(APIView):
    permission_classes = [IsAuthenticated, CanViewEmployees]

    def handle_exception(self, exc):
        return error(str(exc)) if isinstance(exc, DirectoryQueryError) else super().handle_exception(exc)

    @staticmethod
    def body(request) -> dict:
        if not isinstance(request.data, dict):
            raise DirectoryQueryError('The request is not valid.')
        return request.data


class EmployeeDirectoryFieldsView(_DirectoryAPIView):
    def get(self, request):
        from apps.accounts.views.employees_list import directory_queryset

        everyone = directory_queryset(DirectoryRequest(request.user, {}))
        return success('Directory fields retrieved.', data=field_catalogue(permitted_fields(request.user), everyone))


class EmployeeDirectoryListView(_DirectoryAPIView):
    def post(self, request):
        from apps.accounts.views.employees_list import _with_edit_draft_flag

        data = self.body(request)
        paging = DirectoryPageSerializer(data=data)
        if not paging.is_valid():
            return error(first_error(paging.errors))
        fields = permitted_fields(request.user)
        columns = parse_columns(data.get('columns'), fields)
        paginator = Paginator(employees_for(request.user, fields, data), paging.validated_data['page_size'])
        page = paginator.get_page(paging.validated_data['page'])
        return success('Employees retrieved.', data={
            'count': paginator.count, 'page': page.number, 'page_size': paginator.per_page, 'total_pages': paginator.num_pages,
            'results': _with_edit_draft_flag(request.user, table_rows(page.object_list, columns)),
        })


class EmployeeDirectoryViewsView(_DirectoryAPIView):
    def get(self, request):
        fields = permitted_fields(request.user)
        views = EmployeeDirectoryView.objects.filter(user=request.user)     # at most MAX_VIEWS, so there is nothing to page
        return success('Views retrieved.', data=[view_payload(view, fields) for view in views])

    def post(self, request):
        fields = permitted_fields(request.user)
        view = save_view(request.user, self.body(request), fields)
        return success('View saved.', data=view_payload(view, fields), http_status=201)


class EmployeeDirectoryViewDetailView(_DirectoryAPIView):
    def _own(self, request, pk) -> EmployeeDirectoryView | None:
        return EmployeeDirectoryView.objects.filter(pk=pk, user=request.user).first()

    def patch(self, request, pk):
        view = self._own(request, pk)
        if view is None:
            return error('View not found.', http_status=404)
        fields = permitted_fields(request.user)
        return success('View saved.', data=view_payload(save_view(request.user, self.body(request), fields, view), fields))

    def delete(self, request, pk):
        view = self._own(request, pk)
        if view is None:
            return error('View not found.', http_status=404)
        view.delete()
        return success('View deleted.')
