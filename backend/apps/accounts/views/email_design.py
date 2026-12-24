"""Settings > Email Design: read, save and reset the mail design, preview a draft, and send a test mail to yourself."""
import logging

from django.core.cache import cache
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from dataclasses import replace

from apps.accounts.models import AuditLog, EmailDesign, EmailDesignPreset, EmailTemplate
from apps.accounts.serializers_email_design import (
    EmailDesignPreviewSerializer, EmailDesignSerializer, default_design_data,
)
from apps.accounts.services_email_design import TEST_MAIL_LIMIT_PER_HOUR, build_preview, image_url, send_test_mail
from apps.accounts.views.shared import CanManageRoles
from core.responses import error, first_error, get_client_ip, success

logger = logging.getLogger(__name__)


def _audit(request, action: str, changes: dict) -> None:
    AuditLog.objects.create(user=request.user, action=action, module='settings', changes=changes, ip_address=get_client_ip(request))


class EmailDesignView(APIView):
    permission_classes = [IsAuthenticated, CanManageRoles]

    def get(self, request):
        row = EmailDesign.objects.first()
        return success('Email design retrieved.', data=EmailDesignSerializer(row).data if row else default_design_data())

    def put(self, request):
        serializer = EmailDesignSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors), data=serializer.errors)
        row = EmailDesign.objects.first() or EmailDesign()
        for field, value in serializer.validated_data.items():
            setattr(row, field, value)
        row.updated_by = request.user
        row.save()
        _audit(request, 'email_design_updated', dict(serializer.validated_data))
        logger.info('Email design updated by %s', request.user.email)
        return success('Email design saved.', data=EmailDesignSerializer(row).data)

    def delete(self, request):
        """Reset to the built-in design."""
        EmailDesign.objects.all().delete()
        EmailDesignPreset.objects.update(is_default=False)
        _audit(request, 'email_design_reset', {})
        logger.info('Email design reset by %s', request.user.email)
        return success('Email design reset to the default.', data=default_design_data())


def _draft(request):
    """(theme, template or None, error response or None) from the unsaved draft in the request."""
    serializer = EmailDesignPreviewSerializer(data=request.data)
    if not serializer.is_valid():
        return None, None, error(first_error(serializer.errors), data=serializer.errors)
    template = None
    template_id = serializer.validated_data.get('template_id')
    if template_id:
        template = EmailTemplate.objects.filter(pk=template_id).first()
        if template is None:
            return None, None, error('Email template not found.', http_status=status.HTTP_404_NOT_FOUND)
    theme = serializer.to_theme()
    saved = EmailDesign.objects.first()   # the draft form has no pictures of its own; the saved ones stay in the preview
    if saved is not None:
        theme = replace(theme, banner_url=image_url(saved.banner_image), footer_url=image_url(saved.footer_image))
    return theme, template, None


class EmailDesignPreviewView(APIView):
    permission_classes = [IsAuthenticated, CanManageRoles]

    def post(self, request):
        theme, template, failure = _draft(request)
        if failure:
            return failure
        subject, html = build_preview(theme, template)
        return success('Preview generated.', data={'subject': subject, 'html': html})


class EmailDesignTestSendView(APIView):
    permission_classes = [IsAuthenticated, CanManageRoles]

    def post(self, request):
        theme, template, failure = _draft(request)
        if failure:
            return failure
        key = f'email-design-test:{request.user.pk}'
        sent = cache.get(key, 0)
        if sent >= TEST_MAIL_LIMIT_PER_HOUR:
            return error('Too many test mails. Please try again in an hour.', http_status=status.HTTP_429_TOO_MANY_REQUESTS)
        try:
            send_test_mail(request.user, theme, template)
        except Exception as exc:  # the failure is already recorded in the email log by send_test_mail
            logger.warning('Email design test mail to %s failed: %s', request.user.email, exc)
            return error('The test mail could not be sent. Check the SMTP settings and the email log.',
                         http_status=status.HTTP_502_BAD_GATEWAY)
        cache.set(key, sent + 1, 3600)
        return success(f'A test mail was sent to {request.user.email}.')


class EmailDesignImageView(APIView):
    """DELETE ?slot=banner|footer: take the banner or footer picture off the live mail design (the saved designs are not touched)."""
    permission_classes = [IsAuthenticated, CanManageRoles]

    def delete(self, request):
        slot = request.query_params.get('slot')
        row = EmailDesign.objects.first()
        if slot not in ('banner', 'footer') or row is None:
            return error('Choose banner or footer.')
        setattr(row, f'{slot}_image', None)
        row.updated_by = request.user
        row.save()
        _audit(request, 'email_design_updated', {'picture_removed': slot})
        return success('Picture removed.', data=EmailDesignSerializer(row).data)
