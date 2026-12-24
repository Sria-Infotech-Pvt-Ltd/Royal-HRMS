"""Settings > Letters (PDF) > Page designs > Create from a PDF: show a PDF's first page, then make a page design from its banner and footer."""
import base64
import json
import logging
import uuid
from io import BytesIO

from django.core.files.base import ContentFile
from django.db import transaction
from PIL import Image
from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.accounts.letter_pdf_import import MAX_PDF_BYTES, PdfImportError, cut_areas, dominant_colours, preview_first_page
from apps.accounts.models import AuditLog, LetterPageDesign
from apps.accounts.services_letter import update_page_design
from apps.accounts.letter_blocks import LetterError
from apps.accounts.letter_certificate import ARTWORK_NAME_FONT, DEFAULT_NAME_AREA, clean_style
from apps.accounts.views.letter_page_designs import _background_file, _data
from apps.accounts.views.shared import CanManageRoles
from core.file_validation import validate_file_content
from core.responses import error, get_client_ip, success

logger = logging.getLogger(__name__)


def _pdf_from(request):
    upload = request.FILES.get('file')
    if upload is None:
        return None, error('Choose a PDF file.')
    if upload.size > MAX_PDF_BYTES:
        return None, error('The PDF must be 5 MB or smaller.')
    if upload.content_type != 'application/pdf':
        return None, error('Only PDF files can be used.')
    problem = validate_file_content(upload, upload.content_type)
    if problem:
        return None, error(problem)
    return upload.read(), None


def _box(request, field):
    raw = request.data.get(field)
    if not raw:
        return None
    try:
        return json.loads(raw) if isinstance(raw, str) else raw
    except ValueError as exc:
        raise PdfImportError('The chosen area is not valid.') from exc


class PdfPagePreviewView(APIView):
    """POST multipart {file} -> the first page as a picture (data URL), its size and its main colours. Nothing is stored."""
    permission_classes = [IsAuthenticated, CanManageRoles]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        pdf, problem = _pdf_from(request)
        if problem:
            return problem
        try:
            result = preview_first_page(pdf)
        except PdfImportError as exc:
            return error(str(exc))
        data_url = 'data:image/png;base64,' + base64.b64encode(result['png']).decode('ascii')
        return success('Page drawn.', data={'image': data_url, 'width': result['width'], 'height': result['height'],
                                            'page_count': result['page_count'], 'colours': result['colours']})


class PageDesignFromPdfView(APIView):
    """POST multipart {file, name, banner?, footer?, footer_bg?} -> a new page design whose banner and footer images are cut from the PDF.
    `banner` and `footer` are JSON areas as fractions of the page: {"x","y","w","h"}."""
    permission_classes = [IsAuthenticated, CanManageRoles]
    parser_classes = [MultiPartParser, FormParser]

    @transaction.atomic
    def post(self, request):
        pdf, problem = _pdf_from(request)
        if problem:
            return problem
        try:
            boxes = {name: box for name in ('banner', 'footer') if (box := _box(request, name))}
            if not boxes:
                return error('Mark at least the banner or the footer.')
            cuts = cut_areas(pdf, boxes)
            design = LetterPageDesign(name=str(request.data.get('name') or 'Page design from PDF'))
            values = {'name': design.name, 'footer_bg': request.data.get('footer_bg') or design.footer_bg}
            if 'banner' in cuts:
                values['banner_height_mm'] = round(cuts['banner']['height_mm'])
            if 'footer' in cuts:
                values['footer_height_mm'] = round(cuts['footer']['height_mm'])
            update_page_design(design, values)
        except (PdfImportError, LetterError) as exc:
            return error(str(exc))
        for name, cut in cuts.items():
            getattr(design, f'{name}_image').save(f'{name}-{uuid.uuid4().hex[:10]}.png', ContentFile(cut['png']), save=False)
        design.save()
        AuditLog.objects.create(user=request.user, action='letter_page_design_saved', module='settings', object_id=str(design.pk),
                                changes={'page_design': design.name, 'created_from_pdf': True}, ip_address=get_client_ip(request))
        return success('Page design created from the PDF.', data=_data(design), http_status=status.HTTP_201_CREATED)


class CertificateDesignFromFileView(APIView):
    """POST multipart {file, name} -> a new certificate design whose full-page artwork is the file: a PDF (first page, landscape),
    a PNG or a JPEG. The design's accent colour is taken from the artwork's main colour; everything else keeps its defaults."""
    permission_classes = [IsAuthenticated, CanManageRoles]
    parser_classes = [MultiPartParser, FormParser]

    @transaction.atomic
    def post(self, request):
        upload = request.FILES.get('file')
        if upload is None:
            return error('Choose a PDF, PNG or JPEG file.')
        if upload.size > MAX_PDF_BYTES:
            return error('The file must be 5 MB or smaller.')
        if upload.content_type not in ('application/pdf', 'image/png', 'image/jpeg'):
            return error('Only a PDF, PNG or JPEG can be used.')
        problem = validate_file_content(upload, upload.content_type)
        if problem:
            return error(problem)
        artwork, problem = _background_file(upload)
        if artwork is None:
            logger.warning('Certificate artwork refused (%s, %s bytes, %s): %s', upload.content_type, upload.size, upload.name, problem)
            return error(problem)
        values = {'name': str(request.data.get('name') or 'Certificate design from file'), 'layout': 'certificate'}
        accent = _readable_accent(_main_colours(artwork))
        if accent:
            values['accent_color'] = accent
        try:
            design = update_page_design(LetterPageDesign(name=values['name']), values)
        except LetterError as exc:
            return error(str(exc))
        design.style = {**clean_style(design.style), 'name_area': DEFAULT_NAME_AREA, 'script_font': ARTWORK_NAME_FONT}   # only the name is printed over the artwork
        design.background_image.save(f'certificate-{uuid.uuid4().hex[:10]}.png' if artwork.name.endswith('.png') else artwork.name, artwork, save=True)
        AuditLog.objects.create(user=request.user, action='letter_page_design_saved', module='settings', object_id=str(design.pk),
                                changes={'page_design': design.name, 'created_from_file': True}, ip_address=get_client_ip(request))
        return success('Certificate design created.', data=_data(design), http_status=status.HTTP_201_CREATED)


def _main_colours(artwork) -> list[str]:
    """The artwork's brand colours, most common first (an unreadable picture just gives none)."""
    try:
        artwork.seek(0)
        image = Image.open(BytesIO(artwork.read())).convert('RGB')
        artwork.seek(0)
        return dominant_colours(image)
    except Exception:  # noqa: BLE001 - the accent colour is a nicety; never fail the design over it
        return []


def _readable_accent(colours: list[str]) -> str:
    """The first of the artwork's colours that is dark enough to read as heading text on a light page ('' when none is)."""
    for colour in colours:
        red, green, blue = (int(colour[i:i + 2], 16) for i in (1, 3, 5))
        if (0.299 * red + 0.587 * green + 0.114 * blue) < 140:
            return colour
    return ''
