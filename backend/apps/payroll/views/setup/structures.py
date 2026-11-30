"""Salary structures: list, create (as a draft), change while draft, replace rows, check, submit, cancel, copy.

A submitted structure never changes: PATCH and row changes are refused, and "copy" makes the next version as a draft."""
from __future__ import annotations

from django.db import transaction
from django.shortcuts import get_object_or_404

from apps.payroll.models_pay_structure import PayStructure, PayStructureComponent
from apps.payroll.serializers_masters import StructureRowSerializer, StructureSerializer
from apps.payroll.services_salary_masters import (
    MastersError, audit, cancel_structure, check_structure, copy_structure, submit_structure,
)
from apps.payroll.views.setup.shared import SetupView, invalid, page_of, refused
from core.responses import error, success

MAX_ROWS = 100


def _structure(pk):
    return get_object_or_404(PayStructure.objects.prefetch_related('structure_components'), pk=pk)


def _draft_or_error(structure):
    if structure.status != PayStructure.STATUS_DRAFT:
        return error('A submitted or cancelled structure cannot be changed. Copy it to make a new version.')
    return None


class StructureListView(SetupView):
    def get(self, request):
        structures = PayStructure.objects.select_related('copied_from').prefetch_related('structure_components').order_by('code')
        if request.query_params.get('status'):
            structures = structures.filter(status=request.query_params['status'])
        return page_of(request, structures, StructureSerializer, 'Salary structures retrieved.')

    def post(self, request):
        serializer = StructureSerializer(data=request.data)
        if not serializer.is_valid():
            return invalid(serializer)
        if PayStructure.objects.filter(code=serializer.validated_data['code']).exists():
            return error('A structure with this code already exists.', data={'code': 'Already used.'})
        structure = serializer.save(status=PayStructure.STATUS_DRAFT)
        audit(request.user, 'salary_structure_created', structure, {'code': structure.code})
        return success('Salary structure created as a draft.', data=StructureSerializer(structure).data, http_status=201)


class StructureDetailView(SetupView):
    def get(self, request, pk):
        return success('Salary structure retrieved.', data=StructureSerializer(_structure(pk)).data)

    def patch(self, request, pk):
        structure = _structure(pk)
        blocked = _draft_or_error(structure)
        if blocked:
            return blocked
        serializer = StructureSerializer(structure, data=request.data, partial=True)
        if not serializer.is_valid():
            return invalid(serializer)
        if 'code' in serializer.validated_data and PayStructure.objects.filter(code=serializer.validated_data['code']).exclude(pk=pk).exists():
            return error('A structure with this code already exists.', data={'code': 'Already used.'})
        structure = serializer.save()
        return success('Salary structure saved.', data=StructureSerializer(_structure(pk)).data)


class StructureRowsView(SetupView):
    """PUT the full ordered list of rows (earnings and deductions); replaces what was there. Draft structures only."""

    def put(self, request, pk):
        structure = _structure(pk)
        blocked = _draft_or_error(structure)
        if blocked:
            return blocked
        rows = request.data.get('rows')
        if not isinstance(rows, list) or len(rows) > MAX_ROWS:
            return error(f'Send "rows" as a list of at most {MAX_ROWS} components.')
        serializer = StructureRowSerializer(data=rows, many=True)
        if not serializer.is_valid():
            problems = [f'Row {index + 1}: {next(iter(e.values()))[0]}' for index, e in enumerate(serializer.errors) if e]
            return error(problems[0], data={'problems': problems})
        with transaction.atomic():
            structure.structure_components.all().delete()
            PayStructureComponent.objects.bulk_create([
                PayStructureComponent(structure=structure, order=row.pop('order', index), **{**row, 'component_code': row['component_code'].strip().upper()})
                for index, row in enumerate(serializer.validated_data)
            ])
        structure = _structure(pk)
        return success('Structure rows saved.', data={**StructureSerializer(structure).data, 'problems': check_structure(structure)})


class StructureCheckView(SetupView):
    def get(self, request, pk):
        problems = check_structure(_structure(pk))
        return success('No problems found.' if not problems else 'This structure has problems.', data={'problems': problems})


class StructureSubmitView(SetupView):
    def post(self, request, pk):
        try:
            structure = submit_structure(_structure(pk), request.user)
        except MastersError as exc:
            return refused(exc)
        return success('Salary structure submitted. It can no longer be changed.', data=StructureSerializer(structure).data)


class StructureCancelView(SetupView):
    def post(self, request, pk):
        try:
            structure = cancel_structure(_structure(pk), request.user)
        except MastersError as exc:
            return refused(exc)
        return success('Salary structure cancelled.', data=StructureSerializer(structure).data)


class StructureCopyView(SetupView):
    def post(self, request, pk):
        try:
            copy = copy_structure(_structure(pk), request.user, request.data.get('code', ''))
        except MastersError as exc:
            return refused(exc)
        return success('A new draft version was created.', data=StructureSerializer(_structure(copy.pk)).data, http_status=201)
