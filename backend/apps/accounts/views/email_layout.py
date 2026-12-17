"""Settings > Email Templates > design a template's email from blocks: read and save a template's layout, preview a draft, and its versions."""
import logging

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.accounts.email_blocks import BLOCK_TYPES
from apps.accounts.models import AuditLog, EmailLayout, EmailTemplate
from apps.accounts.services_email_layout import (
    LayoutError, draw, restore_version, sample_variables, save_layout, starter_layout, validate_design,
)
from apps.accounts.views.shared import CanManageRoles
from core.responses import error, get_client_ip, success

logger = logging.getLogger(__name__)


def _template(pk):
    return EmailTemplate.objects.filter(pk=pk).first()


def _payload(template, layout) -> dict:
    return {
        'template_id': template.pk, 'template_name': template.display_name, 'variables': template.available_variables,
        'block_types': list(BLOCK_TYPES),
        'has_layout': layout is not None,
        'is_active': bool(layout and layout.is_active),
        'version': layout.version if layout else 0,
        'data': layout.data if layout else starter_layout(template),
    }


def _audit(request, action: str, template, changes: dict) -> None:
    AuditLog.objects.create(user=request.user, action=action, module='settings', object_id=str(template.pk),
                            changes={'template': template.name, **changes}, ip_address=get_client_ip(request))


class EmailLayoutView(APIView):
    """GET a template's design (a starter one when it has none yet); PUT saves it as a new version."""
    permission_classes = [IsAuthenticated, CanManageRoles]

    def get(self, request, pk):
        template = _template(pk)
        if template is None:
            return error('Email template not found.', http_status=status.HTTP_404_NOT_FOUND)
        return success('Email layout retrieved.', data=_payload(template, EmailLayout.objects.filter(template=template).first()))

    def put(self, request, pk):
        template = _template(pk)
        if template is None:
            return error('Email template not found.', http_status=status.HTTP_404_NOT_FOUND)
        try:
            layout = save_layout(template, request.data.get('data'), request.data.get('is_active', False), request.user,
                                 str(request.data.get('note') or ''))
        except LayoutError as exc:
            return error(str(exc))
        _audit(request, 'email_layout_saved', template, {'version': layout.version, 'is_active': layout.is_active})
        logger.info('Email layout of template %s saved (v%s) by %s', template.pk, layout.version, request.user.email)
        return success('Email design saved.', data=_payload(template, layout))


class EmailLayoutPreviewView(APIView):
    """POST {template_id, data, mode?} -> {html}: the draft drawn exactly as a real send would, with the template's variables as [name]."""
    permission_classes = [IsAuthenticated, CanManageRoles]

    def post(self, request):
        template = _template(request.data.get('template_id'))
        if template is None:
            return error('Email template not found.', http_status=status.HTTP_404_NOT_FOUND)
        try:
            design = validate_design(request.data.get('data'))
        except LayoutError as exc:
            return error(str(exc))
        mode = 'dark' if request.data.get('mode') == 'dark' else 'light'
        return success('Preview generated.', data={'html': draw(design, sample_variables(template), mode=mode)})


class EmailLayoutVersionsView(APIView):
    permission_classes = [IsAuthenticated, CanManageRoles]

    def get(self, request, pk):
        layout = EmailLayout.objects.filter(template_id=pk).first()
        rows = [] if layout is None else [
            {'number': v.number, 'note': v.note, 'created_at': v.created_at, 'created_by': v.created_by.full_name if v.created_by else ''}
            for v in layout.versions.select_related('created_by')]
        return success('Versions retrieved.', data={'current': layout.version if layout else 0, 'versions': rows})


class EmailLayoutVersionDetailView(APIView):
    """GET one old version's design; POST restores it as a new version."""
    permission_classes = [IsAuthenticated, CanManageRoles]

    def _find(self, pk, number):
        layout = EmailLayout.objects.filter(template_id=pk).first()
        return layout, (layout.versions.filter(number=number).first() if layout else None)

    def get(self, request, pk, number):
        _layout, version = self._find(pk, number)
        if version is None:
            return error('That version does not exist.', http_status=status.HTTP_404_NOT_FOUND)
        return success('Version retrieved.', data={'number': version.number, 'data': version.data})

    def post(self, request, pk, number):
        layout, version = self._find(pk, number)
        if version is None:
            return error('That version does not exist.', http_status=status.HTTP_404_NOT_FOUND)
        restore_version(layout, number, request.user)
        _audit(request, 'email_layout_restored', layout.template, {'restored': number, 'version': layout.version})
        return success('Version restored.', data=_payload(layout.template, layout))
