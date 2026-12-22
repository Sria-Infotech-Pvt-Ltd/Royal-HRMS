"""Settings > Letters (PDF): the list of letter templates, one letter's wording, its versions, and a live PDF preview."""
import logging

from django.http import HttpResponse
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.accounts.letter_blocks import BLOCK_TYPES, LetterError
from apps.accounts.letter_seed_data import CERTIFICATE_STARTER
from apps.accounts.models import AuditLog, LetterPageDesign, LetterTemplate
from apps.accounts.services_letter import (
    VARIABLES, draw_pdf, duplicate_template, effective_design, restore_version, sample_context, save_template,
)
from apps.accounts.views.shared import CanManageRoles
from core.pagination import paginate, paginated_data
from core.responses import error, get_client_ip, success

logger = logging.getLogger(__name__)

TYPE_LABELS = dict(LetterTemplate.TYPES)


def _summary(template: LetterTemplate) -> dict:
    return {'id': str(template.pk), 'code': template.code, 'name': template.name, 'letter_type': template.letter_type,
            'letter_type_label': TYPE_LABELS.get(template.letter_type, ''), 'is_active': template.is_active, 'version': template.version,
            'page_design_id': str(template.page_design_id) if template.page_design_id else None, 'updated_at': template.updated_at}


def _detail(template: LetterTemplate) -> dict:
    return {**_summary(template), 'data': template.data, 'block_types': list(BLOCK_TYPES),
            'variables': [{'key': key, 'label': label} for key, label in VARIABLES.items()]}


def _audit(request, action: str, template: LetterTemplate, changes: dict) -> None:
    AuditLog.objects.create(user=request.user, action=action, module='settings', object_id=str(template.pk),
                            changes={'letter': template.code, **changes}, ip_address=get_client_ip(request))


def _find(pk):
    return LetterTemplate.objects.filter(pk=pk).first()


class LetterTemplateListView(APIView):
    permission_classes = [IsAuthenticated, CanManageRoles]

    def get(self, request):
        # Certificates have their own list (Settings > Certificates); the PDF letters list never shows them, and the other way round.
        wants_certificates = request.query_params.get('kind') == 'certificate'
        queryset = LetterTemplate.objects.filter(letter_type='certificate') if wants_certificates else LetterTemplate.objects.exclude(letter_type='certificate')
        page, paginator = paginate(queryset, request)
        return success('Letters retrieved.', data=paginated_data(paginator, page, [_summary(item) for item in page.object_list]))

    def post(self, request):
        name = str(request.data.get('name') or '').strip()[:150]
        if not name:
            return error('Give the letter a name.')
        letter_type = request.data.get('letter_type') if request.data.get('letter_type') in TYPE_LABELS else 'custom'
        base = ''.join(ch if ch.isalnum() else '-' for ch in name.lower()).strip('-')[:50] or 'letter'
        code, n = base, 2
        while LetterTemplate.objects.filter(code=code).exists():
            code, n = f'{base}-{n}', n + 1
        template = LetterTemplate(code=code, name=name, letter_type=letter_type)
        if letter_type == 'certificate':
            template.page_design = LetterPageDesign.objects.filter(layout='certificate').order_by('-is_default', 'name').first()
            save_template(template, CERTIFICATE_STARTER, request.user, note='Created')
            _audit(request, 'letter_created', template, {'name': name})
            return success('Certificate created.', data=_detail(template), http_status=status.HTTP_201_CREATED)
        starter = {'blocks': [{'id': 'b1', 'type': 'meta', 'props': {'left': 'Ref: {reference}', 'right': '{letter_date}'}},
                              {'id': 'b2', 'type': 'heading', 'props': {'text': name.upper(), 'size': 'lg'}},
                              {'id': 'b3', 'type': 'paragraph', 'props': {'html': '<p>Dear {employee_name},</p><p>Write your letter here.</p>'}}]}
        save_template(template, starter, request.user, note='Created')
        _audit(request, 'letter_created', template, {'name': name})
        return success('Letter created.', data=_detail(template), http_status=status.HTTP_201_CREATED)


class LetterTemplateDetailView(APIView):
    permission_classes = [IsAuthenticated, CanManageRoles]

    def get(self, request, pk):
        template = _find(pk)
        if template is None:
            return error('Letter not found.', http_status=status.HTTP_404_NOT_FOUND)
        return success('Letter retrieved.', data=_detail(template))

    def put(self, request, pk):
        template = _find(pk)
        if template is None:
            return error('Letter not found.', http_status=status.HTTP_404_NOT_FOUND)
        name = str(request.data.get('name') or template.name).strip()[:150]
        if not name:
            return error('Give the letter a name.')
        try:
            template.name = name
            if 'is_active' in request.data:
                template.is_active = bool(request.data['is_active'])
            save_template(template, request.data.get('data', template.data), request.user, str(request.data.get('note') or ''),
                          page_design_id=request.data.get('page_design_id', None))
        except LetterError as exc:
            return error(str(exc))
        _audit(request, 'letter_saved', template, {'version': template.version, 'is_active': template.is_active})
        logger.info('Letter %s saved (v%s) by %s', template.code, template.version, request.user.email)
        return success('Letter saved.', data=_detail(template))

    def delete(self, request, pk):
        template = _find(pk)
        if template is None:
            return error('Letter not found.', http_status=status.HTTP_404_NOT_FOUND)
        template.is_active = False       # a letter is archived, never deleted, so what was issued stays explainable
        template.save(update_fields=['is_active', 'updated_at'])
        _audit(request, 'letter_archived', template, {})
        return success('Letter archived.', data=_summary(template))


class LetterDuplicateView(APIView):
    permission_classes = [IsAuthenticated, CanManageRoles]

    def post(self, request, pk):
        template = _find(pk)
        if template is None:
            return error('Letter not found.', http_status=status.HTTP_404_NOT_FOUND)
        copy = duplicate_template(template, request.user)
        _audit(request, 'letter_created', copy, {'copied_from': template.code})
        return success('Letter copied.', data=_detail(copy), http_status=status.HTTP_201_CREATED)


class LetterPreviewView(APIView):
    """POST {template_id, data?, page_design_id?} -> the PDF, drawn with made-up values (never a real person's details)."""
    permission_classes = [IsAuthenticated, CanManageRoles]

    def post(self, request):
        template = _find(request.data.get('template_id'))
        if template is None:
            return error('Letter not found.', http_status=status.HTTP_404_NOT_FOUND)
        design = effective_design(template)
        if request.data.get('page_design_id'):
            from apps.accounts.models import LetterPageDesign
            design = LetterPageDesign.objects.filter(pk=request.data['page_design_id']).first() or design
        try:
            pdf = draw_pdf(template, sample_context(), data=request.data.get('data'), design=design)
        except LetterError as exc:
            return error(str(exc))
        response = HttpResponse(pdf, content_type='application/pdf')
        response['Content-Disposition'] = 'inline; filename="preview.pdf"'
        response['Cache-Control'] = 'no-store'
        return response


class LetterVersionsView(APIView):
    permission_classes = [IsAuthenticated, CanManageRoles]

    def get(self, request, pk):
        template = _find(pk)
        if template is None:
            return error('Letter not found.', http_status=status.HTTP_404_NOT_FOUND)
        rows = [{'number': v.number, 'note': v.note, 'created_at': v.created_at, 'created_by': v.created_by.full_name if v.created_by else ''}
                for v in template.versions.select_related('created_by')]
        return success('Versions retrieved.', data={'current': template.version, 'versions': rows})


class LetterVersionDetailView(APIView):
    """GET one old version's wording; POST restores it as a new version."""
    permission_classes = [IsAuthenticated, CanManageRoles]

    def get(self, request, pk, number):
        template = _find(pk)
        version = template.versions.filter(number=number).first() if template else None
        if version is None:
            return error('That version does not exist.', http_status=status.HTTP_404_NOT_FOUND)
        return success('Version retrieved.', data={'number': version.number, 'data': version.data})

    def post(self, request, pk, number):
        template = _find(pk)
        if template is None:
            return error('Letter not found.', http_status=status.HTTP_404_NOT_FOUND)
        try:
            restore_version(template, number, request.user)
        except LetterError as exc:
            return error(str(exc), http_status=status.HTTP_404_NOT_FOUND)
        _audit(request, 'letter_restored', template, {'restored': number, 'version': template.version})
        return success('Version restored.', data=_detail(template))
