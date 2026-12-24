"""Settings > Letters (PDF) > Page designs: the banner, footer band, margins and font shared by many letters."""
import logging
import uuid
from io import BytesIO

from django.core.files.base import ContentFile
from django.db import transaction
from rest_framework import status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.accounts.letter_blocks import LetterError
from apps.accounts.letter_certificate import ARTWORK_NAME_FONT, DEFAULT_NAME_AREA, clean_style
from apps.accounts.letter_pdf_import import PdfImportError, page_as_background
from apps.accounts.models import AuditLog, LetterPageDesign, LetterTemplate
from apps.accounts.services_letter import update_page_design
from apps.accounts.views.shared import CanManageRoles
from core.file_validation import validate_file_content
from core.responses import error, get_client_ip, success
from PIL import Image

logger = logging.getLogger(__name__)

MAX_IMAGE_BYTES = 5 * 1024 * 1024
IMAGE_TYPES = ('image/png', 'image/jpeg')
MIN_ARTWORK_WIDTH_PX = 1400   # below this a full-page picture looks soft when printed
SLOTS = {'banner': 'banner_image', 'footer': 'footer_image', 'background': 'background_image'}


def _data(design: LetterPageDesign) -> dict:
    def url(field):
        try:
            return field.url if field else None
        except ValueError:
            return None
    return {
        'id': str(design.pk), 'name': design.name, 'banner_url': url(design.banner_image), 'banner_height_mm': design.banner_height_mm,
        'banner_first_page_only': design.banner_first_page_only, 'footer_url': url(design.footer_image), 'background_url': url(design.background_image),
        'footer_columns': design.footer_columns, 'footer_bg': design.footer_bg, 'footer_text': design.footer_text,
        'footer_height_mm': design.footer_height_mm, 'font': design.font, 'font_size': design.font_size,
        'margin_side_mm': design.margin_side_mm, 'show_page_number': design.show_page_number, 'is_default': design.is_default,
        'layout': design.layout, 'accent_color': design.accent_color, 'style': clean_style(design.style),
    }


def _audit(request, action: str, design: LetterPageDesign, changes: dict) -> None:
    AuditLog.objects.create(user=request.user, action=action, module='settings', object_id=str(design.pk),
                            changes={'page_design': design.name, **changes}, ip_address=get_client_ip(request))


class PageDesignListView(APIView):
    permission_classes = [IsAuthenticated, CanManageRoles]

    def get(self, request):
        layout = 'certificate' if request.query_params.get('layout') == 'certificate' else 'letter'   # each kind of design has its own list
        return success('Page designs retrieved.', data=[_data(item) for item in LetterPageDesign.objects.filter(layout=layout)[:100]])

    def post(self, request):
        is_certificate = request.data.get('layout') == 'certificate'
        design = LetterPageDesign(name=f'{"Certificate design" if is_certificate else "Page design"} {LetterPageDesign.objects.count() + 1}')
        try:
            update_page_design(design, request.data)
        except LetterError as exc:
            return error(str(exc))
        _audit(request, 'letter_page_design_saved', design, {'created': True})
        return success('Page design created.', data=_data(design), http_status=status.HTTP_201_CREATED)


class PageDesignDetailView(APIView):
    permission_classes = [IsAuthenticated, CanManageRoles]

    def get(self, request, pk):
        design = LetterPageDesign.objects.filter(pk=pk).first()
        if design is None:
            return error('Page design not found.', http_status=status.HTTP_404_NOT_FOUND)
        return success('Page design retrieved.', data=_data(design))

    def put(self, request, pk):
        design = LetterPageDesign.objects.filter(pk=pk).first()
        if design is None:
            return error('Page design not found.', http_status=status.HTTP_404_NOT_FOUND)
        try:
            update_page_design(design, request.data)
        except LetterError as exc:
            return error(str(exc))
        _audit(request, 'letter_page_design_saved', design, {})
        return success('Page design saved.', data=_data(design))

    def delete(self, request, pk):
        design = LetterPageDesign.objects.filter(pk=pk).first()
        if design is None:
            return error('Page design not found.', http_status=status.HTTP_404_NOT_FOUND)
        if design.templates.exists():
            return error('Some letters still use this page design. Move them to another design first.')
        design.delete()
        _audit(request, 'letter_page_design_deleted', design, {})
        return success('Page design deleted.')


class PageDesignUseForAllView(APIView):
    """POST: this design becomes the default AND every letter is moved onto it. Letters are pinned to a design when they are
    created, so the default alone never changes a letter that already has one."""
    permission_classes = [IsAuthenticated, CanManageRoles]

    def post(self, request, pk):
        design = LetterPageDesign.objects.filter(pk=pk).first()
        if design is None:
            return error('Page design not found.', http_status=status.HTTP_404_NOT_FOUND)
        with transaction.atomic():
            LetterPageDesign.objects.filter(layout=design.layout).exclude(pk=design.pk).update(is_default=False)
            LetterPageDesign.objects.filter(pk=design.pk).update(is_default=True)
            # Only the kind it belongs to moves: a certificate design never takes over the PDF letters, and the other way round.
            kind = LetterTemplate.objects.filter(letter_type='certificate') if design.layout == 'certificate' else LetterTemplate.objects.exclude(letter_type='certificate')
            moved = kind.exclude(page_design=design).update(page_design=design)
        _audit(request, 'letter_page_design_saved', design, {'used_for_all_letters': moved})
        return success(f'{moved} letter(s) now use this page design.', data={'moved': moved})


def _background_file(upload):
    """A certificate's artwork as a file to store: a PNG or JPEG as it is, or the first page of a PDF drawn as a picture.
    Returns (file, '') or (None, the reason). Only landscape artwork is accepted, as a certificate page is landscape."""
    content = upload.read()
    upload.seek(0)
    if content.startswith(b'%PDF'):
        try:
            return ContentFile(page_as_background(content), name=f'certificate-{uuid.uuid4().hex[:10]}.png'), ''
        except PdfImportError as exc:
            return None, str(exc)
    try:
        width, height = Image.open(BytesIO(content)).size
    except Exception:  # noqa: BLE001 - anything that is not a readable picture is refused with a plain message
        return None, 'This file could not be read as an image.'
    if height >= width:
        return None, 'Use a landscape certificate (wider than it is tall).'
    if width < MIN_ARTWORK_WIDTH_PX:
        return None, (f'This picture is only {width} pixels wide, so the certificate would print blurred. '
                      f'Use the original PDF, or a picture at least {MIN_ARTWORK_WIDTH_PX} pixels wide (2480 is best).')
    return upload, ''


class PageDesignImageView(APIView):
    """POST multipart {slot: banner|footer, file} sets that image; DELETE ?slot= removes it."""
    permission_classes = [IsAuthenticated, CanManageRoles]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request, pk):
        design = LetterPageDesign.objects.filter(pk=pk).first()
        field = SLOTS.get(str(request.data.get('slot')))
        upload = request.FILES.get('file')
        if design is None or field is None or upload is None:
            return error('Choose banner, footer or background and attach a file.')
        if upload.size > MAX_IMAGE_BYTES:
            return error('The image must be 5 MB or smaller.')
        is_background = request.data.get('slot') == 'background'
        if upload.content_type not in IMAGE_TYPES + (('application/pdf',) if is_background else ()):
            return error('Only PNG or JPEG images' + (' or a PDF' if is_background else '') + ' can be used.')
        problem = validate_file_content(upload, upload.content_type)
        if problem:
            return error(problem)
        if is_background:
            upload, problem = _background_file(upload)
            if upload is None:
                return error(problem)
        old = getattr(design, field)
        if old:
            old.delete(save=False)
        setattr(design, field, upload)
        if is_background and not clean_style(design.style)['name_area']:   # artwork prints only the name, never the template wording over it
            design.style = {**clean_style(design.style), 'name_area': DEFAULT_NAME_AREA, 'script_font': ARTWORK_NAME_FONT}
        design.save()
        _audit(request, 'letter_page_design_saved', design, {'image': request.data.get('slot')})
        return success('Image saved.', data=_data(design))

    def delete(self, request, pk):
        design = LetterPageDesign.objects.filter(pk=pk).first()
        field = SLOTS.get(str(request.query_params.get('slot')))
        if design is None or field is None:
            return error('Choose banner, footer or background.')
        image = getattr(design, field)
        if image:
            image.delete(save=False)
        setattr(design, field, None)
        design.save()
        _audit(request, 'letter_page_design_saved', design, {'image_removed': request.query_params.get('slot')})
        return success('Image removed.', data=_data(design))
