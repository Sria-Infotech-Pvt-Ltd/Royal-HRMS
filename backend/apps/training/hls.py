"""
Converted copies of MinIO training videos: an optimized MP4 and/or an HLS stream.

TRAINING_VIDEO_OUTPUT picks what a conversion produces and which copy players
prefer: 'mp4' (default) — one compressed fast-start H.264 MP4, the profile that
plays smoothly in CareerBuddy (up to 1080p, CRF 28 capped at 1 Mbps, 25 fps,
keyframe every 250 frames, AAC 96k); 'hls' — 360p/480p/720p adaptive stream.
Both copies can exist side by side (separate generation folders, separate
fields), so switching the setting changes playback without reconverting, and
publishing one never deletes the other.

The original MP4 (TrainingMaterial.video_object_key) is never changed: it keeps
playing until a copy is published, and again whenever playback of copies is
switched off (TRAINING_HLS_PLAYBACK). A published copy keeps playing while a
later conversion of the same material runs or fails.

Conversion (Celery task apps.training.tasks.convert_training_video_hls, or the
convert_training_videos_hls management command):

  * One conversion at a time across every worker and the management command —
    ConversionLock, a Redis lock with an owner token, renewed while FFmpeg runs
    and released only by its owner. Holding it also means any other material
    still marked 'processing' was interrupted, so it can be restarted safely.
  * FFmpeg runs with TRAINING_HLS_FFMPEG_THREADS encoder/filter threads at low
    priority (nice). Neither is a hard CPU limit — they only keep the work small
    and let other processes go first.
  * Variants: 360p / 480p / 720p (H.264 + AAC, 25 fps, 6-second segments, a
    keyframe every 6 s so the variants stay aligned), never upscaled.
  * Output is validated (playlists, every segment present, total length, and an
    FFprobe read of each variant) before upload, uploaded to a fresh generation
    prefix, and only then published on the material row. Anything else is
    deleted. Temporary files are always removed.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from dataclasses import dataclass, field

from django.conf import settings
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from apps.training import storage

logger = logging.getLogger(__name__)

FPS = 25
SEGMENT_SECONDS = 6
# name, target short side, video kbps, max kbps, audio kbps — the tested configuration.
VARIANTS = (
    ('360p', 360, 250, 300, 64),
    ('480p', 480, 450, 500, 64),
    ('720p', 720, 800, 900, 96),
)
VARIANT_NAMES = tuple(v[0] for v in VARIANTS)
# Optimized MP4 (the CareerBuddy profile; tested on Skill Up: 0.40 Mbps, VMAF 94 against the 4K original).
OUTPUT_FORMATS = ('mp4', 'hls')
MP4_MAX_SHORT_SIDE = 1080
MP4_CRF = 28
MP4_MAX_KBPS = 1000
MP4_AUDIO_KBPS = 96
MP4_GOP_FRAMES = 250
LOCK_NAME = 'training:hls:conversion'
LOCK_TTL_SECONDS = 300
HEARTBEAT_SECONDS = 30
STALE_PROCESSING_MINUTES = 15
TMP_DIR_PREFIX = 'royalhrms-hls-'
GENERIC_ERROR = 'The video could not be prepared for streaming. It still plays in standard quality.'

_SEGMENT_RE = re.compile(r'^seg_\d{5}\.ts$')
_EXTINF_RE = re.compile(r'^#EXTINF:([0-9.]+)')


class HlsError(Exception):
    """A conversion problem. `message` is safe to show HR (no paths, URLs or credentials).
    permanent=True: retrying the same file cannot help (bad media, failed validation)."""

    def __init__(self, message: str, *, permanent: bool = False):
        super().__init__(message)
        self.message = message
        self.permanent = permanent


# ── Settings / availability ───────────────────────────────────────────────────

def convert_enabled() -> bool:
    return bool(getattr(settings, 'TRAINING_HLS_CONVERT', False))


def playback_enabled() -> bool:
    return bool(getattr(settings, 'TRAINING_HLS_PLAYBACK', False))


def output_format() -> str:
    """'mp4' or 'hls' — what conversions produce and which published copy is preferred."""
    value = str(getattr(settings, 'TRAINING_VIDEO_OUTPUT', 'mp4') or 'mp4').strip().lower()
    return value if value in OUTPUT_FORMATS else 'mp4'


def published_formats(m) -> tuple[str, ...]:
    """Copies of this material that are published (whatever the state of a later conversion)."""
    have = []
    if (m.optimized_mp4 or {}).get('prefix'):
        have.append('mp4')
    if m.hls_prefix and m.hls_variants:
        have.append('hls')
    return tuple(have)


def published_prefixes(m) -> set[str]:
    return {p for p in ((m.optimized_mp4 or {}).get('prefix'), m.hls_prefix) if p}


def mp4_key(m) -> str:
    prefix = (m.optimized_mp4 or {}).get('prefix')
    return f'{prefix}{storage.OPTIMIZED_MP4_NAME}' if prefix else ''


def playback_version(m) -> str:
    """'mp4' | 'hls' | '' (the original). The preferred format when it exists, else the other copy."""
    if not (playback_enabled() and m.video_object_key):
        return ''
    have = published_formats(m)
    if not have:
        return ''
    preferred = output_format()
    return preferred if preferred in have else have[0]


def _bin(name: str) -> str | None:
    return shutil.which(getattr(settings, name, '') or '')


def tools_available() -> bool:
    return bool(_bin('FFMPEG_BIN') and _bin('FFPROBE_BIN'))


def probe_available() -> bool:
    return bool(_bin('FFPROBE_BIN'))


def _threads() -> int:
    return max(1, int(getattr(settings, 'TRAINING_HLS_FFMPEG_THREADS', 1)))


def _low_priority_kwargs() -> dict:
    """Start FFmpeg / FFprobe at low CPU priority (not a hard limit)."""
    if sys.platform == 'win32':
        return {'creationflags': getattr(subprocess, 'BELOW_NORMAL_PRIORITY_CLASS', 0)}
    nice = int(getattr(settings, 'TRAINING_HLS_NICE', 19))
    return {'preexec_fn': (lambda: os.nice(nice)) if nice > 0 else None}


# ── FFprobe ───────────────────────────────────────────────────────────────────

@dataclass
class MediaInfo:
    duration: float
    width: int
    height: int
    has_audio: bool
    video_codec: str = ''
    audio_codec: str = ''


def probe(path: str, timeout: int = 60, extra_args: tuple = ()) -> MediaInfo:
    """Duration, display size (rotation applied) and tracks of a local media file / playlist."""
    exe = _bin('FFPROBE_BIN')
    if not exe:
        raise HlsError('Video tools are not installed on the server.')
    cmd = [exe, '-v', 'error', *extra_args, '-print_format', 'json', '-show_format', '-show_streams', path]
    try:
        out = subprocess.run(cmd, capture_output=True, timeout=timeout, check=False, **_low_priority_kwargs())
    except subprocess.TimeoutExpired:
        raise HlsError('Reading the video took too long.') from None
    if out.returncode != 0:
        # stderr names the input — never logged for a URL input (it would be a signed link).
        detail = '' if '://' in path else out.stderr[-500:].decode('utf-8', 'replace')
        logger.warning('ffprobe failed (rc=%s) %s', out.returncode, detail)
        raise HlsError('The video file could not be read.', permanent=True)
    data = json.loads(out.stdout or b'{}')
    streams = data.get('streams') or []
    video = next((s for s in streams if s.get('codec_type') == 'video'
                  and not (s.get('disposition') or {}).get('attached_pic')), None)
    audio = next((s for s in streams if s.get('codec_type') == 'audio'), None)
    try:
        duration = float((data.get('format') or {}).get('duration') or (video or {}).get('duration') or 0)
    except (TypeError, ValueError):
        duration = 0.0
    if video is None:
        raise HlsError('The file has no video track.', permanent=True)
    w, h = int(video.get('width') or 0), int(video.get('height') or 0)
    if _rotation(video) in (90, 270):
        w, h = h, w
    return MediaInfo(duration=duration, width=w, height=h, has_audio=audio is not None,
                     video_codec=video.get('codec_name') or '', audio_codec=(audio or {}).get('codec_name') or '')


def _rotation(stream: dict) -> int:
    rot = (stream.get('tags') or {}).get('rotate')
    for sd in stream.get('side_data_list') or []:
        if 'rotation' in sd:
            rot = sd['rotation']
    try:
        return int(float(rot or 0)) % 360
    except (TypeError, ValueError):
        return 0


def detect_duration_seconds(path: str) -> int | None:
    """Whole seconds read from the file, or None if it can't be read (tools missing, bad file)."""
    try:
        info = probe(path, timeout=30)
    except Exception as exc:                                       # never blocks an upload
        logger.info('Video length could not be detected: %s', getattr(exc, 'message', type(exc).__name__))
        return None
    return int(round(info.duration)) if info.duration and info.duration > 0 else None


def detect_upload_duration(upload) -> int | None:
    """Length of an uploaded file (Django UploadedFile) — on disk already for large uploads."""
    if not upload or not _bin('FFPROBE_BIN'):
        return None
    path = getattr(upload, 'temporary_file_path', None)
    if callable(path):
        return detect_duration_seconds(path())
    fd, tmp = tempfile.mkstemp(suffix='.mp4', prefix=TMP_DIR_PREFIX)
    try:
        with os.fdopen(fd, 'wb') as f:
            upload.seek(0)
            for chunk in upload.chunks():
                f.write(chunk)
        upload.seek(0)
        return detect_duration_seconds(tmp)
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


# ── Variant plan & FFmpeg command ─────────────────────────────────────────────

def _even(n: float) -> int:
    return max(2, int(round(n / 2.0)) * 2)


def plan_variants(width: int, height: int) -> list[dict]:
    """The tested variants whose size is not above the source (never upscale). A source smaller
    than 360p gets one variant at its own size (named after it, e.g. '240p') with the 360p
    bitrates. Aspect ratio is kept: the short side is scaled to the target and the long side
    follows (portrait videos too)."""
    if width <= 0 or height <= 0:
        raise HlsError('The video size could not be read.', permanent=True)
    short = min(width, height)
    small = _even(short) if short % 2 == 0 else _even(short - 1)
    chosen = [v for v in VARIANTS if v[1] <= short] or [(f'{small}p', small, *VARIANTS[0][2:])]
    out = []
    for name, target, v_k, max_k, a_k in chosen:
        if width >= height:
            h = _even(target)
            w = _even(width * h / height)
        else:
            w = _even(target)
            h = _even(height * w / width)
        out.append({'name': name, 'width': w, 'height': h, 'video_kbps': v_k, 'max_kbps': max_k,
                    'audio_kbps': a_k})
    return out


def build_ffmpeg_command(src: str, out_dir: str, variants: list[dict], has_audio: bool) -> list[str]:
    exe = _bin('FFMPEG_BIN')
    if not exe:
        raise HlsError('Video tools are not installed on the server.')
    n, threads = len(variants), str(_threads())
    out = out_dir.replace(os.sep, '/')        # FFmpeg copies the separator into playlist URIs
    split = f'[0:v]fps={FPS},split={n}' + ''.join(f'[s{i}]' for i in range(n))
    scales = ';'.join(f'[s{i}]scale={v["width"]}:{v["height"]}:flags=bicubic,setsar=1[v{i}]'
                      for i, v in enumerate(variants))
    cmd = [exe, '-hide_banner', '-nostdin', '-y', '-loglevel', 'error',
           '-filter_threads', threads, '-filter_complex_threads', threads, '-threads', threads,
           '-i', src, '-filter_complex', f'{split};{scales}']
    for i in range(n):
        cmd += ['-map', f'[v{i}]']
        if has_audio:
            cmd += ['-map', '0:a:0']
    gop = str(FPS * SEGMENT_SECONDS)
    cmd += ['-c:v', 'libx264', '-preset', 'veryfast', '-profile:v', 'main', '-pix_fmt', 'yuv420p',
            '-r', str(FPS), '-g', gop, '-keyint_min', gop, '-sc_threshold', '0',
            '-force_key_frames', f'expr:gte(t,n_forced*{SEGMENT_SECONDS})']
    for i, v in enumerate(variants):
        cmd += [f'-b:v:{i}', f'{v["video_kbps"]}k', f'-maxrate:v:{i}', f'{v["max_kbps"]}k',
                f'-bufsize:v:{i}', f'{v["max_kbps"] * 2}k']
    if has_audio:
        cmd += ['-c:a', 'aac', '-ac', '2', '-ar', '48000']
        for i, v in enumerate(variants):
            cmd += [f'-b:a:{i}', f'{v["audio_kbps"]}k']
    stream_map = ' '.join((f'v:{i},a:{i},name:{v["name"]}' if has_audio else f'v:{i},name:{v["name"]}')
                          for i, v in enumerate(variants))
    cmd += ['-threads', threads, '-f', 'hls', '-hls_time', str(SEGMENT_SECONDS), '-hls_playlist_type', 'vod',
            '-hls_flags', 'independent_segments', '-hls_segment_type', 'mpegts',
            '-hls_segment_filename', f'{out}/%v/seg_%05d.ts',
            '-master_pl_name', 'master.m3u8', '-var_stream_map', stream_map, f'{out}/%v/index.m3u8']
    return cmd


def plan_mp4(width: int, height: int) -> dict:
    """Size of the optimized MP4: the short side at most 1080 (never upscaled), aspect ratio kept."""
    if width <= 0 or height <= 0:
        raise HlsError('The video size could not be read.', permanent=True)
    scale = min(1.0, MP4_MAX_SHORT_SIDE / min(width, height))
    w, h = _even(width * scale), _even(height * scale)
    return {'name': f'{min(w, h)}p', 'width': w, 'height': h}


def build_mp4_command(src: str, out_path: str, plan: dict, has_audio: bool) -> list[str]:
    """One fast-start H.264 MP4 (CareerBuddy profile), same thread limits as the HLS conversion."""
    exe = _bin('FFMPEG_BIN')
    if not exe:
        raise HlsError('Video tools are not installed on the server.')
    threads = str(_threads())
    cmd = [exe, '-hide_banner', '-nostdin', '-y', '-loglevel', 'error',
           '-filter_threads', threads, '-threads', threads, '-i', src, '-map', '0:v:0']
    if has_audio:
        cmd += ['-map', '0:a:0']
    cmd += ['-vf', f'scale={plan["width"]}:{plan["height"]}:flags=bicubic,setsar=1,fps={FPS},format=yuv420p',
            '-c:v', 'libx264', '-preset', 'medium', '-profile:v', 'high', '-level', '4.0',
            '-crf', str(MP4_CRF), '-maxrate', f'{MP4_MAX_KBPS}k', '-bufsize', f'{MP4_MAX_KBPS * 2}k',
            '-g', str(MP4_GOP_FRAMES), '-keyint_min', str(FPS)]
    cmd += (['-c:a', 'aac', '-b:a', f'{MP4_AUDIO_KBPS}k', '-ac', '2', '-ar', '48000'] if has_audio else ['-an'])
    cmd += ['-threads', threads, '-movflags', '+faststart', '-f', 'mp4', out_path]
    return cmd


def run_ffmpeg(cmd: list[str], *, timeout: float, heartbeat) -> None:
    """Run FFmpeg at low priority. `heartbeat()` is called every HEARTBEAT_SECONDS; returning False
    (lock lost) stops FFmpeg. Raises HlsError on failure / timeout."""
    with tempfile.TemporaryFile() as err:
        proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=err,
                                **_low_priority_kwargs())
        started = time.monotonic()
        try:
            while True:
                try:
                    rc = proc.wait(timeout=HEARTBEAT_SECONDS)
                    break
                except subprocess.TimeoutExpired:
                    if time.monotonic() - started > timeout:
                        raise HlsError('Converting the video took too long.') from None
                    if not heartbeat():
                        raise HlsError('The conversion was interrupted.') from None
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
        if rc != 0:
            err.seek(0)
            logger.error('ffmpeg failed (rc=%s): %s', rc, err.read()[-2000:].decode('utf-8', 'replace'))
            raise HlsError(GENERIC_ERROR, permanent=True)


def conversion_timeout(duration: float) -> float:
    """Generous for one encoder thread: 8x the video length, at least 20 minutes, at most 6 hours."""
    return min(6 * 3600.0, max(1200.0, duration * 8))


# ── Validation ────────────────────────────────────────────────────────────────

def _parse_variant_playlist(text: str) -> tuple[list[str], float, float]:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines or lines[0] != '#EXTM3U':
        raise HlsError(GENERIC_ERROR, permanent=True)
    if '#EXT-X-ENDLIST' not in lines or '#EXT-X-PLAYLIST-TYPE:VOD' not in lines:
        raise HlsError(GENERIC_ERROR, permanent=True)
    target = next((float(ln.split(':', 1)[1]) for ln in lines if ln.startswith('#EXT-X-TARGETDURATION:')), 0.0)
    segments, total = [], 0.0
    for ln in lines:
        m = _EXTINF_RE.match(ln)
        if m:
            total += float(m.group(1))
        elif not ln.startswith('#'):
            if not _SEGMENT_RE.match(ln):
                raise HlsError(GENERIC_ERROR, permanent=True)
            segments.append(ln)
    return segments, total, target


def validate_output(out_dir: str, variants: list[dict], duration: float, has_audio: bool) -> list[dict]:
    """Every playlist and segment present and well-formed, each variant as long as the source
    (±max(1.5 s, 1 %)) and readable by FFprobe as H.264 (+ AAC). Returns the variants to publish."""
    tolerance = max(1.5, duration * 0.01)
    try:
        with open(os.path.join(out_dir, 'master.m3u8'), encoding='utf-8') as f:
            master = f.read()
    except OSError:
        raise HlsError(GENERIC_ERROR, permanent=True) from None
    uris = [ln.strip() for ln in master.splitlines() if ln.strip() and not ln.startswith('#')]
    if not master.startswith('#EXTM3U') or master.count('#EXT-X-STREAM-INF') != len(variants) \
            or uris != [f'{v["name"]}/index.m3u8' for v in variants]:
        raise HlsError(GENERIC_ERROR, permanent=True)
    published = []
    for v in variants:
        vdir = os.path.join(out_dir, v['name'])
        try:
            with open(os.path.join(vdir, 'index.m3u8'), encoding='utf-8') as f:
                segments, total, target = _parse_variant_playlist(f.read())
        except OSError:
            raise HlsError(GENERIC_ERROR, permanent=True) from None
        if not segments or target > SEGMENT_SECONDS + 2 or abs(total - duration) > tolerance:
            logger.error('HLS variant %s invalid: %s segments, %.2fs of %.2fs, target %s',
                         v['name'], len(segments), total, duration, target)
            raise HlsError(GENERIC_ERROR, permanent=True)
        listed = set(segments)
        for name in segments:
            p = os.path.join(vdir, name)
            if not os.path.isfile(p) or os.path.getsize(p) == 0:
                raise HlsError(GENERIC_ERROR, permanent=True)
        extra = {f for f in os.listdir(vdir) if f.endswith('.ts')} - listed
        if extra:
            raise HlsError(GENERIC_ERROR, permanent=True)
        info = probe(os.path.join(vdir, 'index.m3u8'), timeout=120,
                     extra_args=('-protocol_whitelist', 'file,crypto,data'))
        if info.video_codec != 'h264' or (has_audio and info.audio_codec != 'aac') \
                or abs(info.duration - duration) > tolerance:
            logger.error('HLS variant %s failed the playback check (%s/%s, %.2fs)', v['name'],
                         info.video_codec, info.audio_codec, info.duration)
            raise HlsError(GENERIC_ERROR, permanent=True)
        published.append({'name': v['name'], 'width': v['width'], 'height': v['height'],
                          'bandwidth': (v['max_kbps'] + (v['audio_kbps'] if has_audio else 0)) * 1000,
                          'segments': len(segments)})
    return published


def moov_before_mdat(path: str) -> bool:
    """True when the MP4 index (moov) comes before the media data — playback starts at once."""
    try:
        with open(path, 'rb') as f:
            pos = 0
            while True:
                f.seek(pos)
                header = f.read(16)
                if len(header) < 8:
                    return False
                size, kind = int.from_bytes(header[:4], 'big'), header[4:8]
                if size == 1 and len(header) == 16:
                    size = int.from_bytes(header[8:16], 'big')
                if kind == b'moov':
                    return True
                if kind == b'mdat' or size < 8:
                    return False
                pos += size
    except OSError:
        return False


def validate_mp4(path: str, plan: dict, duration: float, has_audio: bool) -> dict:
    """Readable H.264 (+ AAC) at the planned size, as long as the source (±max(1.5 s, 1 %)),
    index at the front. Returns what is stored in TrainingMaterial.optimized_mp4 (without prefix)."""
    tolerance = max(1.5, duration * 0.01)
    if not os.path.isfile(path) or os.path.getsize(path) == 0 or not moov_before_mdat(path):
        raise HlsError(GENERIC_ERROR, permanent=True)
    info = probe(path, timeout=120)
    if info.video_codec != 'h264' or (has_audio and info.audio_codec != 'aac') \
            or (info.width, info.height) != (plan['width'], plan['height']) \
            or abs(info.duration - duration) > tolerance:
        logger.error('Optimized MP4 failed the playback check (%s/%s, %sx%s, %.2fs of %.2fs)', info.video_codec,
                     info.audio_codec, info.width, info.height, info.duration, duration)
        raise HlsError(GENERIC_ERROR, permanent=True)
    size = os.path.getsize(path)
    return {'name': plan['name'], 'width': plan['width'], 'height': plan['height'], 'bytes': size,
            'kbps': int(round(size * 8 / max(info.duration, 0.001) / 1000))}


# ── Playlists served to players ───────────────────────────────────────────────

def master_playlist_for_player(text: str, variant_names: list[str]) -> str:
    """'<name>/index.m3u8' → '<name>.m3u8' (relative to the master playlist URL, served by the API)."""
    out = []
    for ln in text.splitlines():
        s = ln.strip()
        if s and not s.startswith('#'):
            name = s.split('/', 1)[0]
            if s != f'{name}/index.m3u8' or name not in variant_names:
                raise HlsError('Not found.')
            ln = f'{name}.m3u8'
        out.append(ln)
    return '\n'.join(out) + '\n'


def variant_playlist_for_player(text: str, sign) -> str:
    """Each segment line → a fresh temporary signed URL (`sign(segment_file_name)`)."""
    out = []
    for ln in text.splitlines():
        s = ln.strip()
        if s and not s.startswith('#'):
            if not _SEGMENT_RE.match(s):
                raise HlsError('Not found.')
            ln = sign(s)
        out.append(ln)
    return '\n'.join(out) + '\n'


# ── Lock ──────────────────────────────────────────────────────────────────────

class ConversionLock:
    """One conversion at a time across every worker and the management command.

    Redis (the Celery broker) with redis-py's Lock: SET NX + expiry, a random owner token, extend()
    and release() only succeed for the owner (atomic Lua scripts). If a worker dies the lock expires
    after LOCK_TTL_SECONDS. Without Redis (local development) a cache-based fallback is used."""

    def __init__(self, name: str = LOCK_NAME, ttl: int = LOCK_TTL_SECONDS):
        self.name, self.ttl = name, ttl
        self._lock = None
        self._token = uuid.uuid4().hex
        url = getattr(settings, 'CELERY_BROKER_URL', '') or ''
        self._redis_url = url if url.startswith(('redis://', 'rediss://')) else ''

    def _client(self):
        import redis
        return redis.Redis.from_url(self._redis_url, socket_timeout=5, socket_connect_timeout=5)

    def acquire(self) -> bool:
        if self._redis_url:
            self._lock = self._client().lock(self.name, timeout=self.ttl, blocking=False, thread_local=False)
            return bool(self._lock.acquire(blocking=False))
        from django.core.cache import cache
        return bool(cache.add(self.name, self._token, self.ttl))

    def renew(self) -> bool:
        """Reset the expiry; False if this process no longer owns the lock."""
        try:
            if self._redis_url:
                return bool(self._lock and self._lock.extend(self.ttl, replace_ttl=True))
            from django.core.cache import cache
            if cache.get(self.name) != self._token:
                return False
            cache.set(self.name, self._token, self.ttl)
            return True
        except Exception:
            logger.warning('HLS conversion lock could not be renewed', exc_info=True)
            return False

    def release(self) -> None:
        try:
            if self._redis_url:
                if self._lock is not None and self._lock.owned():
                    self._lock.release()
                return
            from django.core.cache import cache
            if cache.get(self.name) == self._token:
                cache.delete(self.name)
        except Exception:
            logger.warning('HLS conversion lock release failed (it expires by itself)', exc_info=True)

    def held_by_anyone(self) -> bool:
        try:
            if self._redis_url:
                return bool(self._client().exists(self.name))
            from django.core.cache import cache
            return cache.get(self.name) is not None
        except Exception:
            return True                                   # unknown: assume busy (never steal work)


# ── Conversion ────────────────────────────────────────────────────────────────

def _tmp_root() -> str:
    return getattr(settings, 'TRAINING_HLS_TMP_DIR', '') or tempfile.gettempdir()


def _cleanup_stale_tmp(root: str) -> None:
    """Holding the lock, no other conversion is running: earlier work directories are leftovers."""
    try:
        for name in os.listdir(root):
            if name.startswith(TMP_DIR_PREFIX):
                shutil.rmtree(os.path.join(root, name), ignore_errors=True)
    except OSError:
        pass


def _check_disk(root: str, source_bytes: int) -> None:
    need = int(getattr(settings, 'TRAINING_HLS_MIN_FREE_MB', 2048)) * 1024 * 1024 + 3 * max(0, source_bytes)
    if shutil.disk_usage(root).free < need:
        raise HlsError('Not enough disk space on the server to convert the video right now.')


def _set(material_id, **fields) -> None:
    from apps.training.models import TrainingMaterial
    fields['hls_updated_at'] = timezone.now()
    TrainingMaterial.objects.filter(pk=material_id).update(**fields)


@dataclass
class Heartbeat:
    lock: ConversionLock | None
    material_id: object
    last: float = field(default_factory=time.monotonic)

    def __call__(self, force: bool = False) -> bool:
        if not force and time.monotonic() - self.last < HEARTBEAT_SECONDS:
            return True
        self.last = time.monotonic()
        if self.lock is not None and not self.lock.renew():
            return False
        _set(self.material_id)
        return True


def convert_material(material_id, lock: ConversionLock | None) -> str:
    """Convert one material (call with the company schema active and `lock` acquired).
    Returns 'ready' | 'failed' | 'retry' | 'skipped' | 'missing' | 'deleted'."""
    from apps.training.models import TrainingMaterial
    M = TrainingMaterial
    m = M.objects.filter(pk=material_id).first()
    if m is None:
        return 'missing'
    if m.material_type != M.TYPE_VIDEO or not m.video_object_key or m.hls_status not in (M.HLS_PENDING,
                                                                                         M.HLS_PROCESSING):
        return 'skipped'
    if m.is_archived:
        _set(m.pk, hls_status='', hls_error='')            # removed from the course: not worth the CPU
        return 'skipped'
    # pending, or processing left behind by an interrupted run (we hold the only lock).
    if not M.objects.filter(pk=m.pk, hls_status__in=(M.HLS_PENDING, M.HLS_PROCESSING)).update(
            hls_status=M.HLS_PROCESSING, hls_error='', hls_attempts=F('hls_attempts') + 1,
            hls_updated_at=timezone.now()):
        return 'skipped'
    m.refresh_from_db()
    beat = Heartbeat(lock, m.pk)
    root = _tmp_root()
    _cleanup_stale_tmp(root)
    _remove_unpublished_generations(m)
    work = None
    uploaded_prefix = ''
    info = None
    try:
        _check_disk(root, m.file_size)
        work = tempfile.mkdtemp(prefix=TMP_DIR_PREFIX, dir=root)
        src = os.path.join(work, 'source.mp4')
        storage.download_video(m.video_object_key, src)
        if not beat(force=True):
            raise HlsError('The conversion was interrupted.')
        info = probe(src)
        if info.duration <= 0:
            raise HlsError('The video length could not be read.', permanent=True)
        fmt = output_format()
        if fmt == 'mp4':
            plan = plan_mp4(info.width, info.height)
            out_path = os.path.join(work, storage.OPTIMIZED_MP4_NAME)
            run_ffmpeg(build_mp4_command(src, out_path, plan, info.has_audio),
                       timeout=conversion_timeout(info.duration), heartbeat=beat)
            published = validate_mp4(out_path, plan, info.duration, info.has_audio)
            uploaded_prefix = storage.new_hls_prefix(m.pk)
            storage.upload_hls_file(out_path, uploaded_prefix + storage.OPTIMIZED_MP4_NAME)
            if not beat():
                raise HlsError('The conversion was interrupted.')
            return _publish(m, uploaded_prefix, published, int(round(info.duration)), fmt='mp4')
        variants = plan_variants(info.width, info.height)
        out = os.path.join(work, 'hls')
        for v in variants:
            os.makedirs(os.path.join(out, v['name']), exist_ok=True)
        run_ffmpeg(build_ffmpeg_command(src, out, variants, info.has_audio),
                   timeout=conversion_timeout(info.duration), heartbeat=beat)
        published = validate_output(out, variants, info.duration, info.has_audio)
        uploaded_prefix = storage.new_hls_prefix(m.pk)
        files = ['master.m3u8'] + [f'{v["name"]}/{f}' for v in variants
                                   for f in sorted(os.listdir(os.path.join(out, v['name'])))]
        for rel in files:
            storage.upload_hls_file(os.path.join(out, *rel.split('/')), uploaded_prefix + rel)
            if not beat():
                raise HlsError('The conversion was interrupted.')
        return _publish(m, uploaded_prefix, published, int(round(info.duration)), fmt='hls')
    except Exception as exc:
        if uploaded_prefix:
            storage.delete_hls_dir(uploaded_prefix)
        permanent = isinstance(exc, HlsError) and exc.permanent
        message = exc.message if isinstance(exc, HlsError) else GENERIC_ERROR
        if not isinstance(exc, HlsError):
            logger.exception('HLS conversion failed for material %s', m.pk)
        else:
            logger.warning('HLS conversion failed for material %s: %s', m.pk, exc.message)
        attempts = M.objects.filter(pk=m.pk).values_list('hls_attempts', flat=True).first() or 0
        retry = not permanent and attempts < int(getattr(settings, 'TRAINING_HLS_MAX_ATTEMPTS', 3))
        fields = {'hls_status': M.HLS_PENDING if retry else M.HLS_FAILED, 'hls_error': '' if retry else message[:255]}
        if info and info.duration > 0:
            fields['detected_duration_seconds'] = int(round(info.duration))
        M.objects.filter(pk=m.pk, hls_status=M.HLS_PROCESSING).update(hls_updated_at=timezone.now(), **fields)
        return 'retry' if retry else 'failed'
    finally:
        if work:
            shutil.rmtree(work, ignore_errors=True)


def _remove_unpublished_generations(m) -> None:
    """Generations other than the published ones (HLS and optimized MP4) are leftovers of interrupted runs."""
    keep = published_prefixes(m)
    try:
        for prefix in storage.list_hls_children(storage.material_hls_dir(m.pk)):
            if prefix not in keep:
                storage.delete_hls_dir(prefix)
    except Exception:
        logger.warning('Could not list HLS leftovers for material %s', m.pk, exc_info=True)


def _publish(m, prefix: str, published, detected: int, fmt: str = 'hls') -> str:
    """Point the material at the new generation — only if it still exists and still has the same
    original video. Only the previous copy of the SAME format is deleted (after the commit): publishing
    an optimized MP4 never touches the HLS stream, and the other way round. The entered length
    (duration_seconds) is never changed here; only the detected length is recorded."""
    from apps.training.models import TrainingMaterial as M
    with transaction.atomic():
        row = M.objects.select_for_update().filter(pk=m.pk).first()
        if row is None or row.video_object_key != m.video_object_key or row.hls_status != M.HLS_PROCESSING:
            transaction.on_commit(lambda: storage.delete_hls_dir(prefix))
            return 'deleted'
        fields = {'hls_status': M.HLS_READY, 'hls_error': '', 'detected_duration_seconds': detected,
                  'hls_updated_at': timezone.now()}
        if fmt == 'mp4':
            old = (row.optimized_mp4 or {}).get('prefix', '')
            fields['optimized_mp4'] = {**published, 'prefix': prefix}
        else:
            old = row.hls_prefix
            fields.update(hls_prefix=prefix, hls_variants=published)
        M.objects.filter(pk=row.pk).update(**fields)
        if old and old != prefix:
            transaction.on_commit(lambda: storage.delete_hls_dir(old))
    return 'ready'


# ── Queueing ──────────────────────────────────────────────────────────────────

def request_conversion(material_id, *, allow_states=('',)) -> bool:
    """Mark a MinIO video 'pending' (only from `allow_states`) and queue it after the commit.
    The conditional UPDATE is what prevents duplicate requests."""
    from apps.training.models import TrainingMaterial as M
    from apps.training.storage import _tenant_schema
    updated = (M.objects.filter(pk=material_id, material_type=M.TYPE_VIDEO, hls_status__in=allow_states,
                                is_archived=False).exclude(video_object_key='')
               .update(hls_status=M.HLS_PENDING, hls_error='', hls_attempts=0, hls_updated_at=timezone.now()))
    if updated:
        schema = _tenant_schema()
        transaction.on_commit(lambda: enqueue(schema, material_id))
    return bool(updated)


def enqueue(schema: str, material_id, countdown: int = 0) -> bool:
    """Send to the dedicated queue. Without a broker (local development, eager mode) nothing is sent —
    the material stays 'pending' for the management command."""
    if getattr(settings, 'CELERY_TASK_ALWAYS_EAGER', False):
        logger.info('No Celery broker: HLS conversion for %s left pending (run convert_training_videos_hls)',
                    material_id)
        return False
    try:
        from apps.training.tasks import convert_training_video_hls
        convert_training_video_hls.apply_async(args=[schema, str(material_id)], countdown=countdown,
                                               queue=settings.TRAINING_HLS_QUEUE)
        return True
    except Exception:
        logger.exception('Could not queue HLS conversion for %s (the recovery job retries it)', material_id)
        return False


def recover_stale(now=None) -> dict:
    """In the current company: 'processing' without a heartbeat for STALE_PROCESSING_MINUTES goes back
    to 'pending'; 'pending' untouched for twice that is queued again (a lost or interrupted message).
    A duplicate message is harmless — the conversion claims the row with a conditional UPDATE."""
    from apps.training.models import TrainingMaterial as M
    from apps.training.storage import _tenant_schema
    now = now or timezone.now()
    stale = now - timezone.timedelta(minutes=STALE_PROCESSING_MINUTES)
    reset = M.objects.filter(hls_status=M.HLS_PROCESSING, hls_updated_at__lt=stale).update(
        hls_status=M.HLS_PENDING, hls_updated_at=now - timezone.timedelta(minutes=STALE_PROCESSING_MINUTES * 2))
    requeued = 0
    schema = _tenant_schema()
    for pk in M.objects.filter(hls_status=M.HLS_PENDING, is_archived=False).filter(
            hls_updated_at__lte=now - timezone.timedelta(minutes=STALE_PROCESSING_MINUTES * 2)
    ).values_list('pk', flat=True):
        M.objects.filter(pk=pk, hls_status=M.HLS_PENDING).update(hls_updated_at=now)
        requeued += int(enqueue(schema, pk))
    return {'reset': reset, 'requeued': requeued}
