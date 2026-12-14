"""
/api/training/ — gated by the 'training' module (apps.tenants.feature_gate).

HR / admin                                               permission
  GET  POST   courses/                                   view · create
  GET  PATCH  DELETE courses/<id>/                       view · edit · delete (archives when history exists)
  POST        courses/<id>/thumbnail/                    edit
  GET  POST   courses/<id>/materials/                    view · edit
  POST        courses/<id>/materials/reorder/            edit
  PATCH DELETE materials/<id>/                           edit (removing keeps employee history)
  POST        courses/<id>/assign/                       assign (employees in the assigner's scope)
  POST        courses/<id>/assign/preview/               assign (counts only; creates nothing)
  GET         courses/<id>/progress/                     view_all_progress / team managers (scoped)
  DELETE      assignments/<id>/                          assign (only while not started)
  POST        assignments/<id>/reset-assessment/         manage_assessments
  GET         assessments/                               manage_assessments (assessments to link)
  GET         employees/                                 assign (picker, scoped; ?course= marks existing assignments)
  GET         dashboard/   GET reports/ (?export=csv)    view_reports / view_all_progress (scoped)
Employee (own assignments only)
  GET   my/   GET my/<assignment>/
  POST  my/<assignment>/materials/<material>/open|progress|confirm/
  POST  my/<assignment>/assessment/start|submit/
Files (access-checked)
  GET   courses/<id>/thumbnail/file/   materials/<id>/file/   materials/<id>/video-source/
  GET   materials/<id>/hls/master.m3u8   materials/<id>/hls/<quality>.m3u8   (HLS stream, signed segments)
HLS streaming (MinIO videos)                             permission
  POST        materials/<id>/hls-retry/                  edit (failed conversions only)
  POST        materials/<id>/confirm-duration/           edit (use the length detected from the file)
"""
from __future__ import annotations

import csv
import datetime
import io
import logging
import os
import uuid

from urllib.parse import urlsplit

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from core.permissions import has_perm
from core.responses import error, get_client_ip, success

from apps.training import hls, services
from apps.training.models import TrainingAssignment, TrainingCourse, TrainingMaterial, TrainingMaterialProgress
from apps.training.storage import (
    MinioVideoError, delete_video, delete_video_after_commit, minio_enabled, minio_video_max_mb, new_video_key,
    ensure_minio_ready, signed_url_ttl_seconds, signed_video_url, upload_video,
    delete_material_hls_after_commit, read_hls_text, signed_hls_url,
)
from apps.training.validation import (
    CONTENT_TYPES, VIDEO_MAX_BYTES, MB, TrainingValidationError, faststart_file, parse_external_video,
    validate_document, validate_minio_video, validate_thumbnail, validate_video,
)

logger = logging.getLogger(__name__)
FORBIDDEN = 'You do not have permission to perform this action.'


def _deny():
    return error(FORBIDDEN, http_status=status.HTTP_403_FORBIDDEN)


def _bad(exc):
    field = getattr(exc, 'field', '')
    return error(str(exc), data={field: [str(exc)]} if field else None,
                 http_status=getattr(exc, 'status', 400))


def _audit(request, action, obj_id, changes=None):
    from apps.accounts.models import AuditLog
    AuditLog.objects.create(user=request.user, action=action, module='training', object_id=str(obj_id),
                            changes=changes or {}, ip_address=get_client_ip(request))


def _date(value, field):
    if value in (None, ''):
        return None
    try:
        return datetime.date.fromisoformat(str(value))
    except ValueError:
        raise TrainingValidationError('Use a date like 2026-12-31.', field) from None


def _bool(value) -> bool:
    return value in (True, 'true', 'True', '1', 1, 'on')


def _person(u):
    return {'id': str(u.pk), 'name': u.full_name or u.email, 'employee_id': u.employee_id or '',
            'branch': u.branch or '', 'department': u.department or ''} if u else None


# ── Serialisation ─────────────────────────────────────────────────────────────

def material_out(m: TrainingMaterial, progress: TrainingMaterialProgress | None = None) -> dict:
    out = {
        'id': str(m.id), 'title': m.title, 'description': m.description, 'material_type': m.material_type,
        'order': m.order, 'is_required': m.is_required, 'file_format': m.file_format, 'file_size': m.file_size,
        'original_name': m.original_name, 'provider': m.provider, 'embed_id': m.embed_id,
        'external_url': m.external_url, 'duration_seconds': m.duration_seconds,
        'min_view_seconds': m.min_view_seconds, 'allow_manual_completion': m.allow_manual_completion,
        'is_tracked': m.is_tracked, 'is_archived': m.is_archived,
        'video_storage': ('minio' if m.video_object_key else 'cloudinary' if m.video_file else ''),
        'detected_duration_seconds': m.detected_duration_seconds,
        'duration_mismatch': duration_mismatch(m),
        'hls_status': m.hls_status if m.video_object_key else '',
        'hls_error': m.hls_error if m.hls_status == TrainingMaterial.HLS_FAILED else '',
        # The copy players get now ('mp4' | 'hls' | '' = the original) and its qualities — a
        # published copy keeps playing while a later conversion is queued, running or failed.
        'playback_version': (version := hls.playback_version(m)),
        'hls_qualities': ([(m.optimized_mp4 or {}).get('name', '')] if version == 'mp4'
                          else [v.get('name') for v in m.hls_variants] if version == 'hls' else []),
    }
    if progress is not None:
        out['progress'] = {
            'opened_at': progress.opened_at.isoformat() if progress.opened_at else None,
            'watched_seconds': round(progress.watched_seconds, 1),
            'last_position_seconds': round(progress.last_position_seconds, 1),
            # The server measures watched time against the material's length only (services.record_heartbeat),
            # so that is the length shown — a corrected length applies to the progress shown too.
            'duration_seconds': m.duration_seconds or progress.duration_seconds,
            'completed_at': progress.completed_at.isoformat() if progress.completed_at else None,
            'completion_method': progress.completion_method,
        }
    return out


DURATION_MISMATCH_SECONDS = 2


def duration_mismatch(m: TrainingMaterial) -> bool:
    """The length detected from the file differs from the length used for progress."""
    return bool(m.detected_duration_seconds and m.duration_seconds
                and abs(m.detected_duration_seconds - m.duration_seconds) >= DURATION_MISMATCH_SECONDS)


def course_out(c: TrainingCourse, *, counts=None, detail=False) -> dict:
    out = {
        'id': str(c.id), 'title': c.title, 'description': c.description, 'category': c.category,
        'owner': _person(c.owner), 'trainer_name': c.trainer_name, 'has_thumbnail': bool(c.thumbnail),
        'duration_minutes': c.duration_minutes, 'is_mandatory': c.is_mandatory, 'is_active': c.is_active,
        'start_date': c.start_date.isoformat() if c.start_date else None,
        'deadline': c.deadline.isoformat() if c.deadline else None,
        'assessment': ({'id': str(c.assessment.id), 'title': c.assessment.title,
                        'pass_percentage': c.assessment.pass_percentage} if c.assessment_id else None),
        'videos_optional': c.videos_optional, 'block_clock_in': c.block_clock_in,
        'auto_assign_new_joiners': c.auto_assign_new_joiners,
        'new_joiner_deadline_days': c.new_joiner_deadline_days,
        'new_joiner_branches': c.new_joiner_branches, 'new_joiner_departments': c.new_joiner_departments,
        'archived': c.archived_at is not None, 'created_at': c.created_at.isoformat(),
    }
    if counts is not None:
        out.update(counts)
    if detail:
        out['materials'] = [material_out(m) for m in c.materials.filter(is_archived=False).order_by('order', 'created_at')]
        out['video_upload'] = video_upload_limits()
    return out


def video_upload_limits() -> dict:
    """What the upload form allows — the same values the server enforces."""
    if minio_enabled():
        # detects_length: the server reads the length from the file (FFprobe), so HR need not enter it.
        return {'max_mb': minio_video_max_mb(), 'formats': ['mp4'], 'detects_length': hls.probe_available()}
    return {'max_mb': VIDEO_MAX_BYTES // MB, 'formats': ['mp4', 'webm']}


def assignment_row(a: TrainingAssignment) -> dict:
    return {
        'id': str(a.id), 'employee': _person(a.employee), 'course_id': str(a.course_id), 'course_title': a.course.title,
        'status': a.display_status, 'source': a.source, 'due_date': a.due_date.isoformat() if a.due_date else None,
        'assigned_at': a.created_at.isoformat(),
        'started_at': a.started_at.isoformat() if a.started_at else None,
        'completed_at': a.completed_at.isoformat() if a.completed_at else None,
        'attempts_used': a.attempts_used, 'best_score_percent': a.best_score_percent,
        'assessment_passed': a.assessment_passed, 'blocks_clock_in': a.course.block_clock_in,
    }


def _progress_percent(a: TrainingAssignment, required_ids: set) -> int:
    if not required_ids:
        return 100 if a.status == TrainingAssignment.STATUS_COMPLETED else 0
    done = sum(1 for p in a.material_progress.all() if p.completed_at and p.material_id in required_ids)
    return round(done * 100 / len(required_ids))


# ── Course parsing ────────────────────────────────────────────────────────────

_COURSE_FIELDS = ('title', 'description', 'category', 'trainer_name', 'duration_minutes', 'is_mandatory', 'is_active',
                  'start_date', 'deadline', 'owner', 'assessment', 'auto_assign_new_joiners',
                  'new_joiner_deadline_days', 'new_joiner_branches', 'new_joiner_departments', 'videos_optional',
                  'block_clock_in')


def _apply_course(c: TrainingCourse, data, user, *, creating: bool):
    from apps.accounts.models import User
    if creating or 'title' in data:
        title = (data.get('title') or '').strip()
        if not title:
            raise TrainingValidationError('Give the course a title.', 'title')
        c.title = title[:200]
    for f in ('description', 'category', 'trainer_name'):
        if f in data:
            setattr(c, f, (data.get(f) or '').strip()[:{'category': 100, 'trainer_name': 150}.get(f, 20000)])
    if 'duration_minutes' in data:
        v = data.get('duration_minutes')
        try:
            c.duration_minutes = None if v in (None, '') else max(1, min(int(v), 100000))
        except (TypeError, ValueError):
            raise TrainingValidationError('Enter the duration in minutes.', 'duration_minutes') from None
    for f in ('is_mandatory', 'is_active', 'auto_assign_new_joiners', 'videos_optional'):
        if f in data:
            setattr(c, f, _bool(data.get(f)))
    if 'start_date' in data:
        c.start_date = _date(data.get('start_date'), 'start_date')
    if 'deadline' in data:
        c.deadline = _date(data.get('deadline'), 'deadline')
    if c.start_date and c.deadline and c.deadline < c.start_date:
        raise TrainingValidationError('The deadline must be on or after the start date.', 'deadline')
    if 'new_joiner_deadline_days' in data:
        try:
            c.new_joiner_deadline_days = max(0, min(int(data.get('new_joiner_deadline_days') or 0), 365))
        except (TypeError, ValueError):
            raise TrainingValidationError('Enter a number of days (0–365).', 'new_joiner_deadline_days') from None
    for f in ('new_joiner_branches', 'new_joiner_departments'):
        if f in data:
            v = data.get(f) or []
            if isinstance(v, str):
                v = [x for x in v.split(',')]
            if not isinstance(v, list):
                raise TrainingValidationError('Send a list of names.', f)
            setattr(c, f, sorted({str(x).strip()[:100] for x in v if str(x).strip()}))
    if 'owner' in data:
        oid = data.get('owner')
        c.owner = User.objects.filter(pk=oid, is_active=True).first() if oid else None
        if oid and c.owner is None:
            raise TrainingValidationError('Choose an active employee as the training owner.', 'owner')
    if 'assessment' in data:
        aid = data.get('assessment')
        if aid and not has_perm(user, 'training.manage_assessments'):
            raise TrainingValidationError('You are not allowed to link assessments.', 'assessment')
        if aid:
            from apps.assessments.models import Assessment, AssessmentItem
            a = Assessment.objects.filter(pk=aid, is_active=True).first()
            if a is None:
                raise TrainingValidationError('Choose an active assessment.', 'assessment')
            if not a.items.filter(item_type=AssessmentItem.TYPE_QUIZ).exists():
                raise TrainingValidationError('That assessment has no MCQ questions.', 'assessment')
            c.assessment = a
        elif has_perm(user, 'training.manage_assessments'):
            c.assessment = None
    if c.videos_optional and not c.assessment_id:
        raise TrainingValidationError(
            'Link an assessment to make video watching optional — employees complete the course by passing it.',
            'videos_optional')
    # "Block Clock-in Until Completion": mandatory courses only, off unless ticked.
    if 'block_clock_in' in data:
        c.block_clock_in = _bool(data.get('block_clock_in'))
        if c.block_clock_in and not c.is_mandatory:
            raise TrainingValidationError('Only a mandatory course can block clock-in.', 'block_clock_in')
    if c.block_clock_in and not c.is_mandatory:
        c.block_clock_in = False                     # made optional: it no longer blocks


# ── HR: courses ───────────────────────────────────────────────────────────────

class CourseListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not has_perm(request.user, 'training.view'):
            return _deny()
        qs = TrainingCourse.objects.select_related('owner', 'assessment')
        if request.query_params.get('archived') != '1':
            qs = qs.filter(archived_at__isnull=True)
        search = (request.query_params.get('search') or '').strip()
        if search:
            qs = qs.filter(Q(title__icontains=search) | Q(category__icontains=search))
        scope = services.assignment_scope_q(request.user)
        counts = {}
        if scope is not None:
            agg = (TrainingAssignment.objects.filter(scope).values('course_id')
                   .annotate(total=Count('id'), completed=Count('id', filter=Q(status='completed'))))
            counts = {r['course_id']: r for r in agg}
        rows = []
        for c in qs[:500]:
            r = counts.get(c.id, {})
            rows.append(course_out(c, counts={'assigned_count': r.get('total', 0),
                                              'completed_count': r.get('completed', 0),
                                              'material_count': c.materials.filter(is_archived=False).count()}))
        return success('Courses.', rows)

    def post(self, request):
        if not has_perm(request.user, 'training.create'):
            return _deny()
        c = TrainingCourse(created_by=request.user)
        try:
            _apply_course(c, request.data, request.user, creating=True)
        except TrainingValidationError as exc:
            return _bad(exc)
        c.save()
        _audit(request, 'training_course_created', c.pk, {'title': c.title})
        return success('Course created.', course_out(c, detail=True), http_status=status.HTTP_201_CREATED)


class CourseDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        if not has_perm(request.user, 'training.view'):
            return _deny()
        c = get_object_or_404(TrainingCourse.objects.select_related('owner', 'assessment'), pk=pk)
        return success('Course.', course_out(c, detail=True))

    def patch(self, request, pk):
        if not has_perm(request.user, 'training.edit'):
            return _deny()
        c = get_object_or_404(TrainingCourse, pk=pk)
        was_blocking = c.block_clock_in and c.is_mandatory and c.is_active and c.archived_at is None
        try:
            _apply_course(c, request.data, request.user, creating=False)
        except TrainingValidationError as exc:
            return _bad(exc)
        if was_blocking and not (c.block_clock_in and c.is_mandatory and c.is_active):
            # Saved state is still the old one here: the periods blocked until now are recorded.
            services.end_blocks_for_course(c, 'course_deactivated' if not c.is_active else 'blocking_turned_off',
                                           user=request.user)
        c.save()
        _audit(request, 'training_course_updated', c.pk, {k: str(request.data.get(k)) for k in request.data
                                                           if k in _COURSE_FIELDS})
        return success('Course saved.', course_out(c, detail=True))

    def delete(self, request, pk):
        if not has_perm(request.user, 'training.delete'):
            return _deny()
        c = get_object_or_404(TrainingCourse, pk=pk)
        if c.assignments.exists():
            services.end_blocks_for_course(c, 'course_archived', user=request.user)
            c.archived_at, c.is_active, c.auto_assign_new_joiners = timezone.now(), False, False
            c.save(update_fields=['archived_at', 'is_active', 'auto_assign_new_joiners', 'updated_at'])
            _audit(request, 'training_course_archived', c.pk, {'title': c.title})
            return success('The course has training history, so it was archived instead of deleted.',
                           {'archived': True})
        _audit(request, 'training_course_deleted', c.pk, {'title': c.title})
        with transaction.atomic():
            for m in c.materials.all():
                _delete_files(m)
            if c.thumbnail:
                c.thumbnail.delete(save=False)
            c.delete()
        return success('Course deleted.', {'archived': False})


def _delete_files(m: TrainingMaterial):
    """Cloudinary files are deleted as before. A MinIO video is deleted only after the surrounding
    transaction commits (call inside transaction.atomic()), and only if it is this company's object."""
    for f in (m.document_file, m.video_file):
        if f:
            try:
                f.delete(save=False)
            except Exception:
                logger.warning('Could not delete training file %s', f.name)
    if m.video_object_key:
        delete_video_after_commit(m.video_object_key)
        delete_material_hls_after_commit(m.pk)          # every HLS generation of the material


class CourseThumbnailView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request, pk):
        if not has_perm(request.user, 'training.edit'):
            return _deny()
        c = get_object_or_404(TrainingCourse, pk=pk)
        upload = request.FILES.get('thumbnail')
        try:
            validate_thumbnail(upload)
        except TrainingValidationError as exc:
            return _bad(exc)
        old = c.thumbnail.name if c.thumbnail else ''
        c.thumbnail = upload
        c.save(update_fields=['thumbnail', 'updated_at'])
        if old:
            try:
                c.thumbnail.storage.delete(old)
            except Exception:
                logger.warning('Could not delete old thumbnail %s', old)
        return success('Thumbnail saved.', {'has_thumbnail': True})


# ── HR: materials ─────────────────────────────────────────────────────────────

class MaterialListCreateView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get(self, request, pk):
        if not has_perm(request.user, 'training.view'):
            return _deny()
        c = get_object_or_404(TrainingCourse, pk=pk)
        return success('Materials.', [material_out(m) for m in services.active_materials(c)])

    def post(self, request, pk):
        if upload_from_untrusted_origin(request):
            logger.warning('Training material upload refused: untrusted origin %r',
                           request.META.get('HTTP_ORIGIN') or _origin_of(request.META.get('HTTP_REFERER', '')))
            return error('Uploads must be made from the Royal HRMS website.', http_status=status.HTTP_403_FORBIDDEN)
        if not has_perm(request.user, 'training.edit'):
            return _deny()
        c = get_object_or_404(TrainingCourse, pk=pk)
        d = request.data
        kind = d.get('material_type')
        title = (d.get('title') or '').strip()
        try:
            if kind not in dict(TrainingMaterial.TYPE_CHOICES):
                raise TrainingValidationError('Choose video, document or external video.', 'material_type')
            if not title:
                raise TrainingValidationError('Give the material a title.', 'title')
            m = TrainingMaterial(course=c, title=title[:200], material_type=kind,
                                 description=(d.get('description') or '').strip())
            _apply_material_options(m, d)
            upload = request.FILES.get('file')
            to_minio = kind == TrainingMaterial.TYPE_VIDEO and minio_enabled()
            mp4_layout = None
            if kind == TrainingMaterial.TYPE_DOCUMENT:
                m.file_format = validate_document(upload)
                m.document_file = upload
            elif to_minio:
                ensure_minio_ready()                        # company schema + configuration first
                mp4_layout = validate_minio_video(upload)
                m.file_format = 'mp4'
            elif kind == TrainingMaterial.TYPE_VIDEO:
                m.file_format = validate_video(upload)
                m.video_file = upload
            else:
                link = parse_external_video(d.get('external_url'))
                m.external_url, m.provider, m.embed_id = link['url'], link['provider'], link['embed_id']
            if upload is not None and kind != TrainingMaterial.TYPE_EXTERNAL_VIDEO:
                m.file_size, m.original_name = upload.size, os.path.basename(upload.name or '')[:255]
            entered_length = m.duration_seconds
            if to_minio:
                # The length read from the file is what progress is measured against (HR's entry is
                # only a fallback when it can't be read).
                detected = hls.detect_upload_duration(upload)
                if detected:
                    m.duration_seconds = m.detected_duration_seconds = detected
            _require_video_length(m)
        except TrainingValidationError as exc:
            return _bad(exc)
        except MinioVideoError as exc:
            return error(str(exc), data={'file': [str(exc)]})
        last = c.materials.order_by('-order').values_list('order', flat=True).first()
        m.order = (last or 0) + 1
        if to_minio:
            # No silent fallback to Cloudinary: a failed MinIO upload fails the request.
            try:
                key = new_video_key()
                # Index moved to the front first when needed (temporary file, removed afterwards).
                with faststart_file(upload, mp4_layout) as source:
                    upload_video(source, key)
            except MinioVideoError as exc:
                return error(str(exc), data={'file': [str(exc)]}, http_status=status.HTTP_502_BAD_GATEWAY)
            except OSError:
                logger.exception('Preparing training video for streaming failed (course %s)', c.pk)
                msg = 'The video could not be prepared for streaming. Please try again.'
                return error(msg, data={'file': [msg]}, http_status=status.HTTP_503_SERVICE_UNAVAILABLE)
            m.video_object_key = key
            try:
                with transaction.atomic():
                    m.save()
                    _audit(request, 'training_material_added', c.pk,
                           {'material': m.title, 'type': kind, 'storage': 'minio',
                            'optimized_for_streaming': not mp4_layout.faststart,
                            'entered_length_seconds': entered_length,
                            'detected_length_seconds': m.detected_duration_seconds})
                    if hls.convert_enabled():
                        hls.request_conversion(m.pk)         # queued once this transaction commits
            except Exception:
                delete_video(key)                           # the row was not saved: remove the object
                raise
            m.refresh_from_db()
        else:
            m.save()
            _audit(request, 'training_material_added', c.pk, {'material': m.title, 'type': kind})
        return success('Material added.', material_out(m), http_status=status.HTTP_201_CREATED)


def _origin_of(url: str) -> str:
    parts = urlsplit(url or '')
    return f'{parts.scheme}://{parts.netloc}'.lower() if parts.scheme and parts.netloc else ''


def _trusted_origin(origin: str) -> bool:
    if not origin:
        return False
    entries = [getattr(settings, 'FRONTEND_URL', ''), *getattr(settings, 'CSRF_TRUSTED_ORIGINS', []),
               *getattr(settings, 'CORS_ALLOWED_ORIGINS', [])]
    for entry in (e.strip().rstrip('/').lower() for e in entries if e):
        if '://*.' in entry:                              # CSRF_TRUSTED_ORIGINS wildcard: https://*.example.com
            scheme, host = entry.split('://*.', 1)
            if origin.startswith(f'{scheme}://') and origin.split('://', 1)[1].endswith(f'.{host}'):
                return True
        elif origin == entry:
            return True
    return False


def upload_from_untrusted_origin(request) -> bool:
    """CSRF guard for material uploads. In production, browser uploads reach Django directly
    (Nginx route, not through Next.js) carrying only the royal_access_token cookie — and SameSite=Lax
    does not withhold that cookie from other *.royalhrms.com sites. So a cookie-only upload must come
    from one of the app's own origins (Origin header, else Referer).
    Requests with an Authorization: Bearer header are not affected: the mobile app sends one, and
    so does the Next.js /api proxy (proxy.ts) — a browser can't add that header to a cross-site
    request without passing the CORS preflight (CORS_ALLOWED_ORIGINS)."""
    if 'royal_access_token' not in request.COOKIES:
        return False
    if request.META.get('HTTP_AUTHORIZATION', '').startswith('Bearer '):
        return False
    origin = (request.META.get('HTTP_ORIGIN') or '').strip().rstrip('/').lower()
    if not origin or origin == 'null':
        origin = _origin_of(request.META.get('HTTP_REFERER', ''))
    return not _trusted_origin(origin)


def _require_video_length(m: TrainingMaterial):
    """Tracked videos need their length from HR: watched time is measured against it, and the
    length reported by the employee's browser is never trusted."""
    if m.is_tracked and not m.duration_seconds:
        raise TrainingValidationError('Enter the video length — it is used to check how much was watched.',
                                      'duration_seconds')


def _apply_material_options(m: TrainingMaterial, d):
    if 'is_required' in d:
        m.is_required = _bool(d.get('is_required'))
    if 'allow_manual_completion' in d:
        m.allow_manual_completion = _bool(d.get('allow_manual_completion'))
    for f, top in (('min_view_seconds', 7200), ('duration_seconds', 86400)):
        if f in d:
            v = d.get(f)
            try:
                val = None if v in (None, '') else max(0, min(int(float(v)), top))
            except (TypeError, ValueError):
                raise TrainingValidationError('Enter a number of seconds.', f) from None
            setattr(m, f, val if f == 'duration_seconds' else (val or 0))


class MaterialDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request, pk):
        if not has_perm(request.user, 'training.edit'):
            return _deny()
        m = get_object_or_404(TrainingMaterial, pk=pk, is_archived=False)
        d = request.data
        try:
            if 'title' in d:
                t = (d.get('title') or '').strip()
                if not t:
                    raise TrainingValidationError('Give the material a title.', 'title')
                m.title = t[:200]
            if 'description' in d:
                m.description = (d.get('description') or '').strip()
            if 'external_url' in d and m.material_type == TrainingMaterial.TYPE_EXTERNAL_VIDEO:
                link = parse_external_video(d.get('external_url'))
                m.external_url, m.provider, m.embed_id = link['url'], link['provider'], link['embed_id']
            _apply_material_options(m, d)
            if 'duration_seconds' in d or 'external_url' in d:
                _require_video_length(m)
        except TrainingValidationError as exc:
            return _bad(exc)
        m.save()
        return success('Material saved.', material_out(m))

    def delete(self, request, pk):
        if not has_perm(request.user, 'training.edit'):
            return _deny()
        m = get_object_or_404(TrainingMaterial, pk=pk, is_archived=False)
        if m.progress.exists():
            m.is_archived = True
            m.save(update_fields=['is_archived', 'updated_at'])
        else:
            with transaction.atomic():
                _delete_files(m)
                m.delete()
        _audit(request, 'training_material_removed', m.course_id, {'material': m.title})
        return success('Material removed.')


class MaterialHlsRetryView(APIView):
    """HR: queue a failed HLS conversion again (the MP4 keeps playing meanwhile)."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        if not has_perm(request.user, 'training.edit'):
            return _deny()
        m = get_object_or_404(TrainingMaterial, pk=pk, is_archived=False, material_type=TrainingMaterial.TYPE_VIDEO)
        if not m.video_object_key:
            return error('Only videos stored in the new video storage can be converted.', http_status=409)
        if not hls.convert_enabled():
            return error('Streaming conversion is switched off. The video still plays in standard quality.',
                         http_status=409)
        with transaction.atomic():
            queued = hls.request_conversion(m.pk, allow_states=(TrainingMaterial.HLS_FAILED,))
            if queued:
                _audit(request, 'training_video_conversion_retried', m.course_id, {'material': m.title})
        m.refresh_from_db()
        if not queued:
            msg = ('This video is already being prepared.' if m.hls_status in (
                TrainingMaterial.HLS_PENDING, TrainingMaterial.HLS_PROCESSING) else 'There is nothing to retry.')
            return error(msg, data={'material': material_out(m)}, http_status=409)
        return success('Conversion queued.', material_out(m))


class MaterialConfirmDurationView(APIView):
    """HR: use the length detected from the file for progress. Completed materials stay completed;
    watched time already recorded is kept and measured against the new length from now on."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        if not has_perm(request.user, 'training.edit'):
            return _deny()
        with transaction.atomic():
            m = get_object_or_404(TrainingMaterial.objects.select_for_update(), pk=pk, is_archived=False,
                                  material_type=TrainingMaterial.TYPE_VIDEO)
            if not duration_mismatch(m):
                return error('The video length already matches the file.', data={'material': material_out(m)},
                             http_status=409)
            old = m.duration_seconds
            m.duration_seconds = m.detected_duration_seconds
            m.save(update_fields=['duration_seconds', 'updated_at'])
            _audit(request, 'training_video_length_corrected', m.course_id,
                   {'material': m.title, 'from_seconds': old, 'to_seconds': m.duration_seconds})
        return success('Video length updated.', material_out(m))


class MaterialReorderView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        if not has_perm(request.user, 'training.edit'):
            return _deny()
        c = get_object_or_404(TrainingCourse, pk=pk)
        ids = [str(x) for x in (request.data.get('order') or [])]
        current = {str(m.id): m for m in services.active_materials(c)}
        if sorted(ids) != sorted(current):
            return error('Send every material of the course exactly once.', data={'order': ['Incomplete list.']})
        with transaction.atomic():
            for n, mid in enumerate(ids, start=1):
                TrainingMaterial.objects.filter(pk=mid).update(order=n)
        return success('Order saved.', [material_out(m) for m in services.active_materials(c)])


# ── HR: assignment ────────────────────────────────────────────────────────────

def _assign_batches(request, scope):
    """The employees an assign request targets, as (queryset, source) batches — or an error response.
    Shared by the real assignment and its preview so both always count the same people."""
    d = request.data
    ids = [str(x) for x in (d.get('employee_ids') or [])]
    departments = [str(x).strip() for x in (d.get('departments') or []) if str(x).strip()]
    branches = [str(x).strip() for x in (d.get('branches') or []) if str(x).strip()]
    everyone = _bool(d.get('all'))
    if not (ids or departments or branches or everyone):
        return None, error('Choose employees, departments, branches or everyone.')
    batches = []
    if everyone:
        batches.append((scope, TrainingAssignment.SOURCE_ALL))
    else:
        if ids:
            found = scope.filter(pk__in=ids)
            if found.count() != len(set(ids)):
                return None, error('Some selected employees are not in your scope.', http_status=403)
            batches.append((found, TrainingAssignment.SOURCE_INDIVIDUAL))
        if departments:
            q = Q()
            for dept in departments:
                q |= Q(department__iexact=dept)
            batches.append((scope.filter(q), TrainingAssignment.SOURCE_DEPARTMENT))
        if branches:
            q = Q()
            for br in branches:
                q |= Q(branch__iexact=br)
            batches.append((scope.filter(q), TrainingAssignment.SOURCE_BRANCH))
    return batches, None


class AssignView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        if not has_perm(request.user, 'training.assign'):
            return _deny()
        c = get_object_or_404(TrainingCourse, pk=pk)
        d = request.data
        scope = services.scoped_employees(request.user).filter(onboarding_status='complete')
        try:
            due = _date(d.get('due_date'), 'due_date')
            if due and due < timezone.localdate():
                raise TrainingValidationError('The due date is in the past.', 'due_date')
        except TrainingValidationError as exc:
            return _bad(exc)
        batches, err = _assign_batches(request, scope)
        if err is not None:
            return err
        ids = [str(x) for x in (d.get('employee_ids') or [])]
        departments = [str(x).strip() for x in (d.get('departments') or []) if str(x).strip()]
        branches = [str(x).strip() for x in (d.get('branches') or []) if str(x).strip()]
        everyone = _bool(d.get('all'))
        results = {'assigned': 0, 'already_assigned': 0}
        try:
            for qs, source in batches:
                r = services.assign_course(c, list(qs), assigned_by=request.user, source=source, due_date=due)
                results['assigned'] += r['assigned']
                results['already_assigned'] += r['already_assigned']
        except services.TrainingError as exc:
            return _bad(exc)
        _audit(request, 'training_assigned', c.pk, {'course': c.title, **results,
                                                    'departments': departments, 'branches': branches,
                                                    'all': everyone, 'employees': len(ids)})
        msg = f'Assigned to {results["assigned"]} employee(s).'
        if results['already_assigned']:
            msg += f' {results["already_assigned"]} already had this course.'
        return success(msg, results)


class AssignPreviewView(APIView):
    """POST courses/<id>/assign/preview/ — same body as assign/; creates nothing. Returns how many
    eligible employees the choice covers, how many already have the course and how many are new."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        if not has_perm(request.user, 'training.assign'):
            return _deny()
        c = get_object_or_404(TrainingCourse, pk=pk)
        scope = services.scoped_employees(request.user).filter(onboarding_status='complete')
        batches, err = _assign_batches(request, scope)
        if err is not None:
            return err
        target = Q(pk__in=[])
        for qs, _source in batches:
            target |= Q(pk__in=qs.values('pk'))
        people = scope.filter(target)
        eligible = people.count()
        already = people.filter(training_assignments__course=c).distinct().count()
        return success('Preview.', {'eligible': eligible, 'already_assigned': already, 'new': eligible - already})


class AssignmentDeleteView(APIView):
    permission_classes = [IsAuthenticated]

    def delete(self, request, pk):
        if not has_perm(request.user, 'training.assign'):
            return _deny()
        scope = services.assignment_scope_q(request.user)
        a = TrainingAssignment.objects.filter(scope, pk=pk).first() if scope is not None else None
        if a is None:
            return error('Assignment not found.', http_status=404)
        if a.status != TrainingAssignment.STATUS_ASSIGNED or a.material_progress.exists():
            return error('This employee has already started the training — it can no longer be removed.',
                         http_status=409)
        _audit(request, 'training_unassigned', a.course_id, {'employee': a.employee.full_name})
        services.end_block(a, 'unassigned', user=request.user)
        a.delete()
        return success('Assignment removed.')


class ExtendDueDateView(APIView):
    """POST assignments/<id>/extend-due-date/ {due_date, reason} — lifts a clock-in block for
    one employee until the new date (the blocked period so far stays in the history)."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        if not has_perm(request.user, 'training.assign'):
            return _deny()
        scope = services.assignment_scope_q(request.user)
        a = (TrainingAssignment.objects.filter(scope, pk=pk).select_related('course', 'employee').first()
             if scope is not None else None)
        if a is None:
            return error('Assignment not found.', http_status=404)
        old = a.due_date
        try:
            due = _date(request.data.get('due_date'), 'due_date')
            if due is None:
                raise TrainingValidationError('Choose the new due date.', 'due_date')
            services.extend_due_date(a, due, request.data.get('reason'), user=request.user)
        except (TrainingValidationError, services.TrainingError) as exc:
            return _bad(exc)
        _audit(request, 'training_due_date_extended', a.course_id, {
            'employee': a.employee.full_name, 'from': str(old), 'to': str(due),
            'reason': (request.data.get('reason') or '').strip()})
        return success('Due date extended.', assignment_row(a))


class ResetAssessmentView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        if not has_perm(request.user, 'training.manage_assessments'):
            return _deny()
        scope = services.assignment_scope_q(request.user)
        a = TrainingAssignment.objects.filter(scope, pk=pk).first() if scope is not None else None
        if a is None:
            return error('Assignment not found.', http_status=404)
        try:
            services.reset_assessment(a)
        except services.TrainingError as exc:
            return _bad(exc)
        _audit(request, 'training_assessment_reset', a.course_id, {'employee': a.employee.full_name})
        return success('Assessment attempts reset.', assignment_row(a))


class AssessmentOptionsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not has_perm(request.user, 'training.manage_assessments'):
            return _deny()
        from apps.assessments.models import Assessment
        # Every assessment, with whether it can be linked and why not — the same rule the course
        # save enforces (active, at least one MCQ question). One query.
        rows = (Assessment.objects.annotate(questions=Count('items', filter=Q(items__item_type='quiz')))
                .order_by('title'))
        out = []
        for a in rows:
            reason = ('Inactive — activate it in Assessments.' if not a.is_active
                      else 'No multiple-choice questions yet — add them under Sections in Assessments.'
                      if not a.questions else '')
            out.append({'id': str(a.id), 'title': a.title, 'questions': a.questions,
                        'pass_percentage': a.pass_percentage, 'eligible': not reason, 'reason': reason})
        return success('Assessments.', out)


PICKER_LIMIT = 300


class EmployeePickerView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not has_perm(request.user, 'training.assign'):
            return _deny()
        qs = services.scoped_employees(request.user).filter(onboarding_status='complete')
        search = (request.query_params.get('search') or '').strip()
        if search:
            qs = qs.filter(Q(full_name__icontains=search) | Q(employee_id__icontains=search) | Q(email__icontains=search))
        all_rows = services.scoped_employees(request.user).filter(onboarding_status='complete')
        people = list(qs.order_by('full_name')[:PICKER_LIMIT])
        out = {
            'employees': [_person(u) for u in people],
            'departments': sorted({d for d in all_rows.values_list('department', flat=True) if d}),
            'branches': sorted({b for b in all_rows.values_list('branch', flat=True) if b}),
            'total': qs.count(),            # matches for the search (the list shows up to PICKER_LIMIT)
            'limit': PICKER_LIMIT,
        }
        # ?course=<id>: mark who already has that course (Assign tab), and count them in the scope.
        course_id = (request.query_params.get('course') or '').strip()
        if course_id:
            try:
                uuid.UUID(course_id)
            except ValueError:
                return error('Course not found.', http_status=404)
            c = get_object_or_404(TrainingCourse, pk=course_id)
            existing = {str(a.employee_id): a for a in TrainingAssignment.objects.filter(
                course=c, employee_id__in=[u.pk for u in people])}
            for row in out['employees']:
                a = existing.get(row['id'])
                row['assignment'] = {'id': str(a.id), 'status': a.display_status} if a else None
            out['eligible_total'] = all_rows.count()
            out['already_assigned_total'] = all_rows.filter(training_assignments__course=c).distinct().count()
        return success('Employees.', out)


# ── HR: progress, dashboard, reports ──────────────────────────────────────────

def _filtered_assignments(request, *, course_id=None):
    scope = services.assignment_scope_q(request.user)
    if scope is None:
        return None
    qs = TrainingAssignment.objects.filter(scope).select_related('employee', 'course')
    p = request.query_params
    course_id = course_id or p.get('course')
    if course_id:
        qs = qs.filter(course_id=course_id)
    if p.get('employee'):
        qs = qs.filter(employee_id=p['employee'])
    if p.get('department'):
        qs = qs.filter(employee__department__iexact=p['department'])
    if p.get('branch'):
        qs = qs.filter(employee__branch__iexact=p['branch'])
    st = p.get('status')
    today = timezone.localdate()
    open_states = (TrainingAssignment.STATUS_ASSIGNED, TrainingAssignment.STATUS_IN_PROGRESS)
    if st == 'overdue':
        qs = qs.filter(status__in=open_states, due_date__lt=today)
    elif st in (TrainingAssignment.STATUS_ASSIGNED, TrainingAssignment.STATUS_IN_PROGRESS):
        qs = qs.filter(status=st).exclude(due_date__lt=today)
    elif st in (TrainingAssignment.STATUS_COMPLETED, TrainingAssignment.STATUS_FAILED):
        qs = qs.filter(status=st)
    try:
        if p.get('from'):
            qs = qs.filter(created_at__date__gte=datetime.date.fromisoformat(p['from']))
        if p.get('to'):
            qs = qs.filter(created_at__date__lte=datetime.date.fromisoformat(p['to']))
    except ValueError:
        pass
    return qs


def _can_see_progress(user) -> bool:
    return services.employee_scope_q(user) is not None


class CourseProgressView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        if not _can_see_progress(request.user):
            return _deny()
        c = get_object_or_404(TrainingCourse, pk=pk)
        qs = _filtered_assignments(request, course_id=c.pk).prefetch_related('material_progress')
        required = services.required_material_ids(c)
        rows = []
        for a in qs.order_by('employee__full_name')[:2000]:
            r = assignment_row(a)
            r['progress_percent'] = _progress_percent(a, required)
            rows.append(r)
        return success('Progress.', rows)


def _stats(qs) -> dict:
    today = timezone.localdate()
    open_states = (TrainingAssignment.STATUS_ASSIGNED, TrainingAssignment.STATUS_IN_PROGRESS)
    return {
        'assigned': qs.count(),
        'completed': qs.filter(status=TrainingAssignment.STATUS_COMPLETED).count(),
        'in_progress': qs.filter(status=TrainingAssignment.STATUS_IN_PROGRESS).exclude(due_date__lt=today).count(),
        'not_started': qs.filter(status=TrainingAssignment.STATUS_ASSIGNED).exclude(due_date__lt=today).count(),
        'overdue': qs.filter(status__in=open_states, due_date__lt=today).count(),
        'failed': qs.filter(status=TrainingAssignment.STATUS_FAILED).count(),
        'assessment_passed': qs.filter(assessment_passed=True).count(),
        'assessment_failed': qs.filter(assessment_passed=False).count(),
    }


class DashboardView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not (has_perm(request.user, 'training.view_reports') or _can_see_progress(request.user)):
            return _deny()
        qs = _filtered_assignments(request)
        if qs is None:
            qs = TrainingAssignment.objects.none()
        courses = TrainingCourse.objects.filter(archived_at__isnull=True)
        out = {'total_courses': courses.count(), 'active_courses': courses.filter(is_active=True).count(),
               'employees_assigned': qs.values('employee_id').distinct().count(), **_stats(qs)}
        out['completion_percent'] = round(out['completed'] * 100 / out['assigned']) if out['assigned'] else 0
        return success('Training dashboard.', out)


class ReportView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not has_perm(request.user, 'training.view_reports'):
            return _deny()
        qs = _filtered_assignments(request)
        if qs is None:
            return _deny()
        qs = qs.prefetch_related('material_progress').order_by('course__title', 'employee__full_name')[:5000]
        required_by_course: dict = {}
        rows = []
        for a in qs:
            if a.course_id not in required_by_course:
                required_by_course[a.course_id] = services.required_material_ids(a.course)
            r = assignment_row(a)
            r['progress_percent'] = _progress_percent(a, required_by_course[a.course_id])
            rows.append(r)
        if request.query_params.get('export') == 'csv':
            buf = io.StringIO()
            w = csv.writer(buf)
            w.writerow(['Employee', 'Employee ID', 'Department', 'Branch', 'Course', 'Status', 'Progress %',
                        'Assigned', 'Due', 'Completed', 'Best score %', 'Attempts'])
            for r in rows:
                e = r['employee']
                w.writerow([_csv_safe(v) for v in [e['name'], e['employee_id'], e['department'], e['branch'], r['course_title'],
                            r['status'], r['progress_percent'], r['assigned_at'][:10], r['due_date'] or '',
                            (r['completed_at'] or '')[:10], '' if r['best_score_percent'] is None
                            else r['best_score_percent'], r['attempts_used']]])
            resp = HttpResponse(buf.getvalue(), content_type='text/csv')
            resp['Content-Disposition'] = 'attachment; filename="training-report.csv"'
            return resp
        return success('Training report.', rows)


def _csv_safe(value):
    """Text a spreadsheet would run as a formula (=, +, -, @, tab, CR) is prefixed with ' ."""
    if isinstance(value, str) and value[:1] in ('=', '+', '-', '@', '\t', '\r'):
        return "'" + value
    return value


# ── Employee: My Learning ─────────────────────────────────────────────────────

def _my_assignment(request, pk) -> TrainingAssignment | None:
    return (TrainingAssignment.objects.select_related('course', 'course__assessment')
            .filter(pk=pk, employee=request.user, course__archived_at__isnull=True).first())


def my_course_out(a: TrainingAssignment, detail=False) -> dict:
    c = a.course
    mats = list(services.active_materials(c))
    progress = {p.material_id: p for p in a.material_progress.all()}
    required = {m.id for m in mats if services.material_required(c, m)}
    done = {mid for mid, p in progress.items() if p.completed_at and mid in required}
    out = {
        **assignment_row(a), 'progress_percent': round(len(done) * 100 / len(required)) if required else (
            100 if a.status == TrainingAssignment.STATUS_COMPLETED else 0),
        'course': {k: v for k, v in course_out(c).items() if k not in (
            'auto_assign_new_joiners', 'new_joiner_deadline_days', 'new_joiner_branches', 'new_joiner_departments')},
        'material_count': len(mats),
        'starts_on': start.isoformat() if (start := services.starts_on(a)) else None,
    }
    if detail:
        out['materials'] = []
        for m in mats:
            row = material_out(m, progress.get(m.id) or TrainingMaterialProgress(material=m))
            row['is_required'] = services.material_required(c, m)      # videos may be optional for the course
            out['materials'].append(row)
        out['assessment'] = services.assessment_state(a)
    return out


class MyTrainingListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = (TrainingAssignment.objects.filter(employee=request.user, course__archived_at__isnull=True)
              .select_related('course', 'course__owner', 'course__assessment').prefetch_related('material_progress'))
        return success('My training.', [my_course_out(a) for a in qs])


class MyTrainingDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        a = _my_assignment(request, pk)
        if a is None:
            return error('Training not found.', http_status=404)
        return success('Training.', my_course_out(a, detail=True))


def _my_material(request, pk, material_id):
    a = _my_assignment(request, pk)
    if a is None:
        return None, None
    m = TrainingMaterial.objects.filter(pk=material_id, course_id=a.course_id, is_archived=False).first()
    return a, m


class MyMaterialActionView(APIView):
    """open | progress (video heartbeat) | confirm (document read / untracked video watched)."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk, material_id, action):
        a, m = _my_material(request, pk, material_id)
        if a is None or m is None:
            return error('Training material not found.', http_status=404)
        if a.status == TrainingAssignment.STATUS_FAILED:
            return error('This training is closed — contact HR.', http_status=409)
        try:
            if action == 'open':
                p = services.record_open(a, m)
            elif action == 'progress':
                try:
                    position = float(request.data.get('position') or 0)
                    duration = request.data.get('duration')
                    duration = float(duration) if duration not in (None, '') else None
                except (TypeError, ValueError):
                    return error('position and duration must be numbers.')
                p = services.record_heartbeat(a, m, position, duration)
            elif action == 'confirm':
                p = services.confirm_material(a, m)
            else:
                return error('Unknown action.', http_status=404)
        except services.TrainingError as exc:
            return _bad(exc)
        a.refresh_from_db()
        return success('Saved.', {'material': material_out(m, p), 'status': a.display_status,
                                  'assessment': services.assessment_state(a)})


class MyAssessmentView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk, action):
        a = _my_assignment(request, pk)
        if a is None:
            return error('Training not found.', http_status=404)
        try:
            if action == 'start':
                attempt, questions = services.start_attempt(a)
                return success('Assessment started.', {
                    'attempt_id': str(attempt.id), 'attempt_number': attempt.attempt_number,
                    'started_at': attempt.started_at.isoformat(), 'questions': questions,
                    'time_limit_mins': services.assessment_state(a)['time_limit_mins']})
            if action == 'submit':
                attempt = services.submit_attempt(a, request.data.get('answers') or {})
                a.refresh_from_db()
                return success('Assessment submitted.', {
                    'score': attempt.score, 'max_score': attempt.max_score, 'percentage': attempt.percentage,
                    'pass_percentage': attempt.pass_percentage, 'passed': attempt.passed,
                    'status': a.display_status, 'assessment': services.assessment_state(a)})
        except services.TrainingError as exc:
            return _bad(exc)
        return error('Unknown action.', http_status=404)


# ── Files ─────────────────────────────────────────────────────────────────────

def _can_open_material(user, m: TrainingMaterial) -> bool:
    if services.can_manage_courses(user):
        return True
    return TrainingAssignment.objects.filter(employee=user, course_id=m.course_id,
                                             course__archived_at__isnull=True).exists() and not m.is_archived


def _read(field) -> bytes:
    reader = getattr(field.storage, 'read_via_download_api', None)
    if reader:
        return reader(field.name)
    with field.open('rb') as fh:
        return fh.read()


def _ranged(content: bytes, content_type: str, range_header: str):
    """Serve bytes with HTTP Range support (local storage video playback)."""
    total = len(content)
    if range_header.startswith('bytes='):
        try:
            start_s, end_s = range_header[6:].split(',')[0].split('-')
            start = int(start_s) if start_s else max(0, total - int(end_s))
            end = min(int(end_s), total - 1) if (end_s and start_s) else total - 1
        except ValueError:
            start, end = 0, total - 1
        if start >= total:
            resp = HttpResponse(status=416)
            resp['Content-Range'] = f'bytes */{total}'
            return resp
        resp = HttpResponse(content[start:end + 1], status=206, content_type=content_type)
        resp['Content-Range'] = f'bytes {start}-{end}/{total}'
    else:
        resp = HttpResponse(content, content_type=content_type)
    resp['Accept-Ranges'] = 'bytes'
    return resp


def _private(resp, filename=''):
    resp['Cache-Control'] = 'private, no-store'
    resp['X-Content-Type-Options'] = 'nosniff'
    if filename:
        resp['Content-Disposition'] = f'inline; filename="{filename}"'
    return resp


class MaterialFileView(APIView):
    """The document / uploaded video bytes, only for assigned employees and course managers."""
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        m = get_object_or_404(TrainingMaterial, pk=pk)
        if not _can_open_material(request.user, m):
            return error('Not found.', http_status=404)
        if m.material_type == TrainingMaterial.TYPE_VIDEO and m.video_object_key:
            # Played from a signed storage link (video-source); never loaded into the server's memory.
            return error('Reload the page to play this video.', http_status=status.HTTP_409_CONFLICT)
        field = m.document_file if m.material_type == TrainingMaterial.TYPE_DOCUMENT else m.video_file
        if not field:
            return error('This material has no file.', http_status=404)
        try:
            content = _read(field)
        except Exception:
            logger.exception('Training file %s could not be read', m.pk)
            return error('The file could not be loaded. Please try again.', http_status=502)
        ctype = CONTENT_TYPES.get(m.file_format, 'application/octet-stream')
        safe = f'{m.title[:60].replace(chr(34), "")}.{m.file_format or "bin"}'
        if m.material_type == TrainingMaterial.TYPE_VIDEO:
            return _private(_ranged(content, ctype, request.META.get('HTTP_RANGE', '')))
        return _private(HttpResponse(content, content_type=ctype), safe)


class MaterialVideoSourceView(APIView):
    """{url} — a signed, private playback URL for an uploaded video (cloud storage),
    or {url: null} when the file must be streamed through the API (local storage)."""
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        m = get_object_or_404(TrainingMaterial, pk=pk, material_type=TrainingMaterial.TYPE_VIDEO)
        if not _can_open_material(request.user, m) or not (m.video_file or m.video_object_key):
            return error('Not found.', http_status=404)
        if m.video_object_key:
            return self._minio(m)
        signer = getattr(m.video_file.storage, 'signed_playback_url', None)
        url = None
        if signer:
            try:
                url = signer(m.video_file.name, m.file_format)
            except Exception:
                logger.exception('Signed URL failed for training video %s', m.pk)
        resp = success('Video source.', {'url': url, 'content_type': CONTENT_TYPES.get(m.file_format, 'video/mp4')})
        resp['Cache-Control'] = 'private, no-store'
        return resp

    @staticmethod
    def _optimized_url(m: TrainingMaterial) -> str | None:
        """Signed link to the published optimized MP4 (HR preview, employee playback and the HLS
        fallback all use it), or None — then the original is served."""
        if not (hls.playback_enabled() and 'mp4' in hls.published_formats(m)):
            return None
        try:
            return signed_hls_url(hls.mp4_key(m))
        except MinioVideoError:
            logger.warning('Optimized copy of training video %s is outside this company; original served', m.pk)
        except Exception:
            logger.exception('Signed URL failed for the optimized copy of training video %s', m.pk)
        return None

    @staticmethod
    def _minio(m: TrainingMaterial):
        """A fresh signed link per request (the player asks again when one expires). Never stored or logged."""
        optimized = MaterialVideoSourceView._optimized_url(m)
        try:
            url = optimized or signed_video_url(m.video_object_key)
        except MinioVideoError:
            logger.warning('Training video %s has a storage key outside this company; refused', m.pk)
            return error('Not found.', http_status=404)
        except Exception:
            logger.exception('Signed URL failed for training video %s', m.pk)
            return error('The video is temporarily unavailable. Please try again.',
                         http_status=status.HTTP_502_BAD_GATEWAY)
        hls_stream = hls_source(m)
        resp = success('Video source.', {'url': url, 'content_type': 'video/mp4',
                                         'expires_in': signed_url_ttl_seconds(), 'hls': hls_stream,
                                         'version': 'hls' if hls_stream else 'mp4' if optimized else 'original'})
        resp['Cache-Control'] = 'private, no-store'
        return resp


def hls_source(m: TrainingMaterial) -> dict | None:
    """The HLS stream to try first ({qualities}), or None — then only the MP4 is played.
    Offered when HLS is the version to play (preferred, or the only copy). A published stream keeps
    playing while a later conversion runs or fails. The player builds the playlist URL itself
    (materials/<id>/hls/master.m3u8 under its API base)."""
    if hls.playback_version(m) != 'hls':
        return None
    return {'qualities': [v.get('name') for v in m.hls_variants]}


class MaterialHlsPlaylistView(APIView):
    """HLS playlists of a ready stream, with the same access check as the MP4. The master playlist
    lists the quality playlists (relative URLs, served here too); each quality playlist lists its
    segments as temporary signed storage URLs — fresh on every request, so a player whose links
    expired simply reloads the playlist. Nothing is cached by browsers or proxies."""
    permission_classes = [IsAuthenticated]

    def get(self, request, pk, name):
        m = get_object_or_404(TrainingMaterial, pk=pk, material_type=TrainingMaterial.TYPE_VIDEO)
        if not _can_open_material(request.user, m) or hls_source(m) is None:
            return error('Not found.', http_status=404)
        names = [v.get('name') for v in m.hls_variants]
        try:
            if name == 'master':
                text = hls.master_playlist_for_player(_cached_playlist(m.hls_prefix + 'master.m3u8'), names)
            elif name in names:
                base = f'{m.hls_prefix}{name}/'
                text = hls.variant_playlist_for_player(_cached_playlist(base + 'index.m3u8'),
                                                       lambda seg: signed_hls_url(base + seg))
            else:
                return error('Not found.', http_status=404)
        except (MinioVideoError, hls.HlsError):
            logger.warning('HLS playlist refused for training video %s', m.pk)
            return error('Not found.', http_status=404)
        except Exception:
            logger.exception('HLS playlist failed for training video %s', m.pk)
            return error('The video is temporarily unavailable. Please try again.',
                         http_status=status.HTTP_502_BAD_GATEWAY)
        resp = HttpResponse(text, content_type='application/vnd.apple.mpegurl')
        resp['Cache-Control'] = 'private, no-store'
        resp['X-Content-Type-Options'] = 'nosniff'
        return resp


def _cached_playlist(key: str) -> str:
    """Playlists of a published generation never change (a new conversion writes a new prefix),
    so the stored text is cached server-side; signed URLs are added per request and never cached."""
    from django.core.cache import cache
    ck = f'training:hls:pl:{key}'
    text = cache.get(ck)
    if text is None:
        text = read_hls_text(key)
        cache.set(ck, text, 3600)
    return text


class CourseThumbnailFileView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        c = get_object_or_404(TrainingCourse, pk=pk)
        allowed = has_perm(request.user, 'training.view') or c.assignments.filter(employee=request.user).exists()
        if not allowed or not c.thumbnail:
            return error('Not found.', http_status=404)
        try:
            content = _read(c.thumbnail)
        except Exception:
            return error('The image could not be loaded.', http_status=502)
        ctype = 'image/png' if content.startswith(b'\x89PNG') else 'image/jpeg'
        resp = HttpResponse(content, content_type=ctype)
        resp['Cache-Control'] = 'private, max-age=300'
        resp['X-Content-Type-Options'] = 'nosniff'
        return resp

