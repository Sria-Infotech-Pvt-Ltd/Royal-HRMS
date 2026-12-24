"""Settings > Email Design > Saved designs: make a design from an uploaded image, PDF or Word file, rename or delete it, and make one the default."""
import base64
import json
import logging

from django.db import transaction
from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.accounts.email_design_import import DesignImportError, pieces, preview
from apps.accounts.models import AuditLog, EmailDesignPreset
from apps.accounts.services_email_design import image_url
from apps.accounts.services_email_design_preset import PresetError, clean_name, create_preset, delete_preset, make_default
from apps.accounts.views.shared import CanManageRoles
from core.file_validation import validate_file_content
from core.responses import error, get_client_ip, success

logger = logging.getLogger(__name__)

PICTURE_TYPES = {'image/png', 'image/jpeg', 'application/pdf',
                 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'}


def _data(preset: EmailDesignPreset) -> dict:
    return {'id': str(preset.pk), 'name': preset.name, 'accent_color': preset.accent_color, 'hero_color': preset.hero_color,
            'banner_url': image_url(preset.banner_image) or None, 'footer_url': image_url(preset.footer_image) or None,
            'is_default': preset.is_default, 'created_at': preset.created_at}


def _audit(request, action: str, preset, changes: dict | None = None) -> None:
    AuditLog.objects.create(user=request.user, action=action, module='settings', object_id=str(preset.pk),
                            changes={'email_design': preset.name, **(changes or {})}, ip_address=get_client_ip(request))


def _upload(request):
    """(bytes, None) of the uploaded file, or (None, error response)."""
    upload = request.FILES.get('file')
    if upload is None:
        return None, error('Choose an image, PDF or Word file.')
    if upload.size > 5 * 1024 * 1024:
        return None, error('The file must be 5 MB or smaller.')
    if upload.content_type not in PICTURE_TYPES:
        return None, error('Use a PNG or JPEG picture, a PDF, or a Word (.docx) file.')
    problem = validate_file_content(upload, upload.content_type)
    if problem:
        return None, error(problem)
    return upload.read(), None


def _boxes(request) -> dict:
    boxes = {}
    for name in ('banner', 'footer'):
        raw = request.data.get(name)
        if raw:
            try:
                boxes[name] = json.loads(raw) if isinstance(raw, str) else raw
            except ValueError as exc:
                raise DesignImportError('The chosen area is not valid.') from exc
    return boxes


def _indexes(request) -> dict:
    result = {}
    for name in ('banner', 'footer'):
        raw = request.data.get(f'{name}_picture')
        if raw not in (None, ''):
            try:
                result[name] = int(raw)
            except ValueError as exc:
                raise DesignImportError('The chosen picture is not valid.') from exc
    return result


class PresetListView(APIView):
    permission_classes = [IsAuthenticated, CanManageRoles]

    def get(self, request):
        return success('Saved designs retrieved.', data=[_data(item) for item in EmailDesignPreset.objects.all()[:100]])


class PresetDetailView(APIView):
    permission_classes = [IsAuthenticated, CanManageRoles]

    def put(self, request, pk):
        preset = EmailDesignPreset.objects.filter(pk=pk).first()
        if preset is None:
            return error('Saved design not found.', http_status=status.HTTP_404_NOT_FOUND)
        try:
            preset.name = clean_name(request.data.get('name'), exclude_pk=preset.pk)
        except PresetError as exc:
            return error(str(exc))
        preset.save(update_fields=['name', 'updated_at'])
        _audit(request, 'email_design_preset_saved', preset, {'renamed': True})
        return success('Saved design renamed.', data=_data(preset))

    def delete(self, request, pk):
        preset = EmailDesignPreset.objects.filter(pk=pk).first()
        if preset is None:
            return error('Saved design not found.', http_status=status.HTTP_404_NOT_FOUND)
        if preset.is_default:
            return error('This is the default design. Make another design the default first.', http_status=status.HTTP_409_CONFLICT)
        _audit(request, 'email_design_preset_deleted', preset)
        delete_preset(preset)
        return success('Saved design deleted.')


class PresetMakeDefaultView(APIView):
    """POST: the design becomes the default and goes onto the live mail design, so every mail from now on uses it."""
    permission_classes = [IsAuthenticated, CanManageRoles]

    def post(self, request, pk):
        preset = EmailDesignPreset.objects.filter(pk=pk).first()
        if preset is None:
            return error('Saved design not found.', http_status=status.HTTP_404_NOT_FOUND)
        make_default(preset, request.user)
        _audit(request, 'email_design_preset_default', preset)
        logger.info('Email design "%s" made the default by %s', preset.name, request.user.email)
        preset.refresh_from_db()
        return success('This design is now used for every email.', data=_data(preset))


class ImportPreviewView(APIView):
    """POST multipart {file} -> the page as a picture (image or PDF) or the file's pictures (Word), and its main colours. Nothing is stored."""
    permission_classes = [IsAuthenticated, CanManageRoles]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        data, problem = _upload(request)
        if problem:
            return problem
        try:
            result = preview(data)
        except DesignImportError as exc:
            return error(str(exc))

        def url(png: bytes) -> str:
            return 'data:image/png;base64,' + base64.b64encode(png).decode('ascii')

        out = {'kind': result['kind'], 'colours': result['colours']}
        if result['kind'] == 'docx':
            out['pictures'] = [{'index': p['index'], 'image': url(p['png']), 'width': p['width'], 'height': p['height']} for p in result['pictures']]
        else:
            out.update(image=url(result['png']), width=result['width'], height=result['height'])
        return success('File read.', data=out)


class ImportCreateView(APIView):
    """POST multipart {file, name, accent?, hero?, banner?, footer?} (image/PDF: areas as page fractions {x,y,w,h}) or
    {banner_picture?, footer_picture?} (Word: the chosen picture numbers) -> a new saved design."""
    permission_classes = [IsAuthenticated, CanManageRoles]
    parser_classes = [MultiPartParser, FormParser]

    @transaction.atomic
    def post(self, request):
        data, problem = _upload(request)
        if problem:
            return problem
        try:
            cuts = pieces(data, boxes=_boxes(request), picture_indexes=_indexes(request))
            preset = create_preset(request.data.get('name'), request.data.get('accent'), request.data.get('hero'),
                                   cuts.get('banner'), cuts.get('footer'), request.user)
        except (DesignImportError, PresetError) as exc:
            return error(str(exc))
        _audit(request, 'email_design_preset_saved', preset, {'created_from_file': True})
        return success('Design saved.', data=_data(preset), http_status=status.HTTP_201_CREATED)
