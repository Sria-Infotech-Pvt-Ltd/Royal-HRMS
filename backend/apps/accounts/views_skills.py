"""My Profile → Skills & Certificates (self-service, like the profile's documents and photo).

GET    /employees/me/skills/                         → the signed-in employee's skills (paginated)
POST   /employees/me/skills/                         → add one skill: skill_name, optional certificate file
DELETE /employees/me/skills/<id>/                    → remove one of their skills (and its certificate file)
GET    /employees/me/skills/<id>/certificate/        → open its certificate (streamed; storage is private)

Everything here acts on request.user's own skills only; someone else's skill answers "not found". Reading is open to everyone;
adding and removing follow the profile self-edit permission (employees.edit_own_profile), as every other self-edit of the
profile does: without it, skills are managed by HR on the employee record (views_employee_skills). Added skills are
secondary skills; HR can make one primary. Each change is audit-logged on the employee record."""
import logging

import requests as http_req
from django.http import StreamingHttpResponse
from rest_framework import status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.accounts.models import AuditLog, EmployeeSkill
from apps.accounts.serializers_skills import EmployeeSkillCreateSerializer, EmployeeSkillSerializer
from core.pagination import paginate, paginated_data
from core.permissions import has_perm
from core.responses import error, first_error, get_client_ip, success

logger = logging.getLogger(__name__)


_SELF_EDIT_PERMISSION = 'employees.edit_own_profile'
_MANAGED_BY_HR = 'Your skills are managed by HR. Ask them to update your record.'


def _own_skill(user, skill_id):
    return EmployeeSkill.objects.filter(id=skill_id, employee=user).first()


def _audit(request, action: str, name: str) -> None:
    AuditLog.objects.create(
        user=request.user, action=action, module='employees', object_id=str(request.user.pk),
        changes={'skill': name, 'source': 'self_service'}, branch=request.user.branch or '', ip_address=get_client_ip(request),
    )


class MySkillListCreateView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes     = [MultiPartParser, FormParser, JSONParser]

    def get(self, request):
        queryset = EmployeeSkill.objects.filter(employee=request.user).select_related('skill').order_by('created_at')
        page_obj, paginator = paginate(queryset, request)
        serializer = EmployeeSkillSerializer(page_obj.object_list, many=True, context={'request': request})
        return success('Skills retrieved.', paginated_data(paginator, page_obj, serializer.data))

    def post(self, request):
        if not has_perm(request.user, _SELF_EDIT_PERMISSION):
            return error(_MANAGED_BY_HR, http_status=status.HTTP_403_FORBIDDEN)
        serializer = EmployeeSkillCreateSerializer(data=request.data, context={'employee': request.user})
        if not serializer.is_valid():
            return error(first_error(serializer.errors), data=serializer.errors)
        certificate = serializer.validated_data.get('certificate')
        skill = EmployeeSkill.objects.create(
            employee=request.user,
            skill_text=serializer.validated_data['skill_name'],
            certificate=certificate or '',
            certificate_name=certificate.name if certificate else '',
            certificate_size=certificate.size if certificate else None,
        )
        _audit(request, 'employee_skill_added', skill.skill_text)
        logger.info('Skill %s added by user %s (certificate: %s)', skill.id, request.user.pk, bool(certificate))
        return success(
            'Skill added.', EmployeeSkillSerializer(skill, context={'request': request}).data,
            http_status=status.HTTP_201_CREATED,
        )


class MySkillDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def delete(self, request, skill_id):
        if not has_perm(request.user, _SELF_EDIT_PERMISSION):
            return error(_MANAGED_BY_HR, http_status=status.HTTP_403_FORBIDDEN)
        skill = _own_skill(request.user, skill_id)
        if skill is None:
            return error('Skill not found.', http_status=status.HTTP_404_NOT_FOUND)
        if skill.certificate:
            try:
                skill.certificate.delete(save=False)
            except Exception:
                # The row still goes: an unreachable storage must not keep a skill the employee removed on their profile.
                logger.warning('Could not delete the certificate file of skill %s', skill.id, exc_info=True)
        name = skill.skill.name if skill.skill_id and skill.skill else skill.skill_text
        skill.delete()
        _audit(request, 'employee_skill_removed', name)
        logger.info('Skill %s removed by user %s', skill_id, request.user.pk)
        return success('Skill removed.')


class MySkillCertificateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, skill_id):
        skill = _own_skill(request.user, skill_id)
        if skill is None or not skill.certificate:
            return error('Certificate not found.', http_status=status.HTTP_404_NOT_FOUND)
        try:
            upstream = http_req.get(skill.certificate.url, stream=True, timeout=30)
            upstream.raise_for_status()
        except Exception:
            logger.error('Skill certificate fetch failed skill=%s', skill.id, exc_info=True)
            return error('File temporarily unavailable.', http_status=status.HTTP_502_BAD_GATEWAY)

        is_pdf = skill.certificate_name.lower().endswith('.pdf')
        content_type = 'application/pdf' if is_pdf else upstream.headers.get('content-type', 'application/octet-stream')
        response = StreamingHttpResponse(upstream.iter_content(chunk_size=8192), content_type=content_type)
        safe_name = skill.certificate_name.replace('"', '')
        response['Content-Disposition'] = f'inline; filename="{safe_name}"'
        if 'content-length' in upstream.headers:
            response['Content-Length'] = upstream.headers['content-length']
        response['Cache-Control'] = 'no-store'
        return response
