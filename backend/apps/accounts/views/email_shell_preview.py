"""Wraps a template body in the company's saved email design, exactly as a real send would, for the previews shown while HR picks a template.

The screens used to draw this shell themselves with a fixed look, so a saved Email Design never showed up in them."""
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.accounts.email_layouts import premium_email_wrapper
from apps.accounts.services_email_design import load_theme
from apps.accounts.utils import _get_company_branding
from core.responses import error, success

MAX_BODY_CHARS = 200_000


class EmailShellPreviewView(APIView):
    """POST /settings/email-templates/shell-preview/ {body, heading?} -> {html}. Nothing is stored or sent."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        body = request.data.get('body')
        heading = request.data.get('heading') or ''
        if not isinstance(body, str) or not isinstance(heading, str):
            return error('body must be text.')
        if len(body) > MAX_BODY_CHARS:
            return error('The preview is too large.')
        html = premium_email_wrapper(body, *_get_company_branding(), heading=heading[:200], theme=load_theme())
        return success('Preview generated.', data={'html': html})
