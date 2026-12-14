"""
Convert existing MinIO training videos of one company — or inspect / recover conversions.

The format produced is TRAINING_VIDEO_OUTPUT ('mp4' = optimized MP4, default; 'hls' = HLS stream).
Defaults to a dry run (nothing is read from storage, nothing is written). Pass --apply to act.
Videos are processed one at a time, in this process, holding the same lock as the Celery worker,
so it never runs alongside another conversion. Idempotent: videos that already have the selected
format are skipped; videos converted to the other format only with --reconvert (their existing copy
is kept and keeps playing); failed ones only with --retry-failed. Material IDs, assignments,
progress, attempts, completions and the entered length are never touched; the original MP4 stays as
it is. Cloudinary videos are never included.

Usage:
    python manage.py convert_training_videos_hls --schema tenant_ris                    # dry run: list
    python manage.py convert_training_videos_hls --schema tenant_ris --apply            # convert all
    python manage.py convert_training_videos_hls --schema tenant_ris --material <uuid> --apply
    python manage.py convert_training_videos_hls --schema tenant_ris --material <uuid> --reconvert --apply
    python manage.py convert_training_videos_hls --schema tenant_ris --retry-failed --apply
    python manage.py convert_training_videos_hls --schema tenant_ris --probe-durations  # read-only
    python manage.py convert_training_videos_hls --schema tenant_ris --recover-stale --apply
    python manage.py convert_training_videos_hls --schema tenant_ris --cleanup-orphans [--apply]
"""
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.training import hls, storage
from apps.training.models import TrainingMaterial as M


class Command(BaseCommand):
    help = 'Convert / inspect HLS streaming copies of MinIO training videos for one company.'

    def add_arguments(self, parser):
        parser.add_argument('--schema', required=True, help='Company schema, e.g. tenant_ris')
        parser.add_argument('--material', action='append', default=[], help='Only this material id (repeatable)')
        parser.add_argument('--apply', action='store_true', help='Actually do it (default: dry run)')
        parser.add_argument('--retry-failed', action='store_true', help='Also convert videos whose conversion failed')
        parser.add_argument('--reconvert', action='store_true',
                            help='Also convert videos that only have the other format (that copy is kept)')
        parser.add_argument('--probe-durations', action='store_true',
                            help='Read-only: compare the entered length with the length in each file')
        parser.add_argument('--recover-stale', action='store_true',
                            help='Put interrupted conversions back in the queue (as the 10-minute job does)')
        parser.add_argument('--cleanup-orphans', action='store_true',
                            help='Delete HLS files no material points at (interrupted / deleted)')

    def handle(self, *args, **o):
        from django_tenants.utils import schema_context
        from apps.tenants.models import Client
        if not Client.objects.filter(schema_name=o['schema']).exists():
            raise CommandError(f'No company with schema {o["schema"]!r}.')
        with schema_context(o['schema']):
            if o['probe_durations']:
                return self._probe(o)
            if o['recover_stale']:
                return self._recover(o)
            if o['cleanup_orphans']:
                return self._with_lock(o, self._cleanup)
            return self._convert(o)

    # ── selection ──

    def _targets(self, o):
        qs = M.objects.filter(material_type=M.TYPE_VIDEO, is_archived=False).exclude(video_object_key='')
        if o['material']:
            qs = qs.filter(pk__in=o['material'])
            missing = set(o['material']) - {str(pk) for pk in qs.values_list('pk', flat=True)}
            if missing:
                raise CommandError(f'Not a current MinIO video of this company: {", ".join(sorted(missing))}')
        return list(qs.select_related('course').order_by('course__title', 'order', 'created_at'))

    def _line(self, m, note):
        have = '+'.join(hls.published_formats(m)) or 'original only'
        self.stdout.write(f'  {m.pk}  {m.course.title[:40]!r} / {m.title[:40]!r}  '
                          f'[{m.hls_status or "none"}; {have}]  {note}')

    # ── convert ──

    def _action(self, m, o):
        fmt = hls.output_format()
        if fmt in hls.published_formats(m):
            return None, f'skip — already converted ({fmt})'
        if m.hls_status == M.HLS_FAILED and not o['retry_failed']:
            return None, f'skip — failed earlier ({m.hls_error or "no detail"}); use --retry-failed'
        if m.hls_status == M.HLS_READY and not o['reconvert']:
            return None, f'skip — has {"+".join(hls.published_formats(m)) or "a copy"} only; use --reconvert for {fmt}'
        return 'convert', f'convert → {fmt}'

    def _convert(self, o):
        targets = self._targets(o)
        if not targets:
            self.stdout.write('No MinIO training videos found.')
            return
        if not o['apply']:
            self.stdout.write(self.style.WARNING('DRY RUN — nothing is changed. Add --apply to convert.'))
            for m in targets:
                self._line(m, self._action(m, o)[1])
            return
        if not hls.tools_available():
            raise CommandError('ffmpeg / ffprobe not found (FFMPEG_BIN / FFPROBE_BIN).')
        self._with_lock(o, lambda lock: self._convert_all(targets, o, lock))

    def _convert_all(self, targets, o, lock):
        results = {}
        for m in targets:
            action, note = self._action(m, o)
            if action is None:
                self._line(m, note)
                results['skipped'] = results.get('skipped', 0) + 1
                continue
            # pending / processing rows are claimed as they are by convert_material (we hold the lock).
            allowed = ('',) + ((M.HLS_FAILED,) if o['retry_failed'] else ()) + ((M.HLS_READY,) if o['reconvert'] else ())
            M.objects.filter(pk=m.pk, hls_status__in=allowed).update(
                hls_status=M.HLS_PENDING, hls_error='', hls_attempts=0, hls_updated_at=timezone.now())
            self._line(m, 'converting…')
            started = timezone.now()
            result = hls.convert_material(m.pk, lock)
            m.refresh_from_db()
            secs = int((timezone.now() - started).total_seconds())
            style = self.style.SUCCESS if result == 'ready' else self.style.ERROR
            extra = f' — {m.hls_error}' if result == 'failed' else ''
            self.stdout.write(style(f'    → {result} in {secs}s{extra}'))
            results[result] = results.get(result, 0) + 1
        self.stdout.write(f'Done: {results}')

    # ── helpers ──

    def _with_lock(self, o, fn):
        lock = hls.ConversionLock()
        if not lock.acquire():
            raise CommandError('Another video conversion is running. Try again when it has finished.')
        try:
            return fn(lock)
        finally:
            lock.release()

    def _probe(self, o):
        """Read-only. FFprobe reads the stored MP4 over a temporary signed link (headers only)."""
        if not hls.probe_available():
            raise CommandError('ffprobe not found (FFPROBE_BIN).')
        for m in self._targets(o):
            url = storage._client().generate_presigned_url(
                'get_object', Params={'Bucket': storage._bucket(), 'Key': m.video_object_key}, ExpiresIn=600)
            try:
                info = hls.probe(url, timeout=60)
                actual = f'{info.duration:.1f}s ({info.width}x{info.height})'
                diff = abs(round(info.duration) - (m.duration_seconds or 0)) >= 2
            except hls.HlsError as exc:
                actual, diff = f'unreadable: {exc.message}', False
            note = f'entered {m.duration_seconds}s, file {actual}' + ('  ← DIFFERENT' if diff else '')
            self._line(m, note)

    def _recover(self, o):
        if not o['apply']:
            stale = M.objects.filter(hls_status=M.HLS_PROCESSING).count()
            pending = M.objects.filter(hls_status=M.HLS_PENDING).count()
            self.stdout.write(f'DRY RUN — processing: {stale}, pending: {pending}. Add --apply to recover.')
            return
        self.stdout.write(str(hls.recover_stale()))

    def _cleanup(self, lock):
        root = storage.tenant_hls_prefix()
        rows = {m.pk.hex: m for m in M.objects.only('pk', 'hls_prefix', 'optimized_mp4', 'video_object_key')}
        apply = self._apply
        removed = 0
        for mdir in storage.list_hls_children(root):
            hex_id = mdir[len(root):].strip('/')
            m = rows.get(hex_id)
            if m is None or not m.video_object_key:
                targets = [mdir]
            else:
                keep = hls.published_prefixes(m)                # the HLS stream and the optimized MP4
                targets = [g for g in storage.list_hls_children(mdir) if g not in keep]
            for prefix in targets:
                self.stdout.write(f'  {"delete" if apply else "would delete"} {prefix[len(root):]}')
                if apply:
                    storage.delete_hls_dir(prefix)
                removed += 1
        self.stdout.write(f'{removed} orphaned HLS director{"y" if removed == 1 else "ies"}'
                          f'{"" if apply else " (dry run — add --apply)"}.')

    def execute(self, *args, **options):
        self._apply = bool(options.get('apply'))
        return super().execute(*args, **options)
