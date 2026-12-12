"use client";

// Shows one learning material and reports progress to the API:
//  * uploaded / direct-link video: <video>, playback position every 10 s while playing
//    (MinIO videos with a ready stream play as adaptive HLS via hls.js / native HLS, else the MP4)
//  * YouTube: the YouTube IFrame player API, same 10 s reports
//  * Vimeo: embedded; completion only by confirmation when HR allows it
//  * PDF: shown inline; PowerPoint / Word: downloaded; then "I have read this"
// Opening a material never completes it — the server decides completion.

import { useCallback, useEffect, useRef, useState } from "react";
import type HlsType from "hls.js";
import type { ErrorData, Level } from "hls.js";
import { API } from "@/lib/api/endpoints";
import clientApi from "@/lib/clientApi";
import { useToast } from "@/components/ToastProvider";
import {
  MAX_HLS_RECOVERIES, apiError, canConfirm, embedUrl, fileUrl, formatDuration, hlsMasterUrl, isExpiredLinkStatus,
  materialHint, qualityMenu, resumePosition, secondsUntilConfirm, shouldRefreshVideo, type Material,
  type QualityOption,
} from "@/lib/training";

const HEARTBEAT_MS = 10_000;

interface YTPlayer { getCurrentTime(): number; getDuration(): number; getPlayerState(): number; destroy(): void }
interface YTNamespace {
  Player: new (el: HTMLElement, opts: Record<string, unknown>) => YTPlayer;
  PlayerState: { PLAYING: number; ENDED: number; PAUSED: number };
}
declare global {
  interface Window { YT?: YTNamespace; onYouTubeIframeAPIReady?: () => void }
}

let ytLoading: Promise<YTNamespace> | null = null;
function loadYouTubeApi(): Promise<YTNamespace> {
  if (window.YT?.Player) return Promise.resolve(window.YT);
  if (!ytLoading) {
    ytLoading = new Promise((resolve, reject) => {
      const prev = window.onYouTubeIframeAPIReady;
      window.onYouTubeIframeAPIReady = () => { prev?.(); if (window.YT) resolve(window.YT); };
      const s = document.createElement("script");
      s.src = "https://www.youtube.com/iframe_api";
      s.async = true;
      s.onerror = () => { ytLoading = null; reject(new Error("YouTube player could not load")); };
      document.head.appendChild(s);
    });
  }
  return ytLoading;
}

export default function MaterialViewer({ assignmentId, material: m, disabled, onProgress }: {
  assignmentId: string; material: Material; disabled: boolean; onProgress: () => void;
}) {
  const { showToast } = useToast();
  const [busy, setBusy] = useState(false);
  const [local, setLocal] = useState<Material>(m);
  const [, tick] = useState(0);

  const post = useCallback(async (action: "open" | "progress" | "confirm", body: Record<string, unknown> = {}) => {
    if (disabled) return null;
    const res = await clientApi.post<{ data: { material: Material } }>(
      API.training.myMaterial(assignmentId, m.id, action), body);
    const next = res.data.data.material;
    const wasDone = !!local.progress?.completed_at;
    setLocal(next);
    if (!wasDone && next.progress?.completed_at) onProgress();
    return next;
  }, [assignmentId, m.id, disabled, local.progress?.completed_at, onProgress]);

  // Record "opened" once the material is shown (never completes it).
  useEffect(() => {
    if (!m.progress?.opened_at) post("open").catch(() => undefined);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [m.id]);

  // Countdown for the document minimum reading time.
  useEffect(() => {
    if (m.material_type !== "document" || local.progress?.completed_at) return;
    const t = setInterval(() => tick(n => n + 1), 1000);
    return () => clearInterval(t);
  }, [m.material_type, local.progress?.completed_at]);

  async function confirm() {
    setBusy(true);
    try {
      await post("confirm");
      showToast("Marked as complete.", "success");
    } catch (e) {
      showToast(apiError(e, "Could not save."), "error");
    } finally {
      setBusy(false);
    }
  }

  const wait = secondsUntilConfirm(local);
  const done = !!local.progress?.completed_at;

  return (
    <div className="card card-body" data-testid="material-viewer">
      <div style={{ display: "flex", justifyContent: "space-between", gap: 10, marginBottom: 10, flexWrap: "wrap" }}>
        <div>
          <div style={{ fontWeight: 600, fontSize: 15 }}>{m.title}</div>
          {m.description && <div className="text-[12px] text-[var(--on-variant)] mt-1">{m.description}</div>}
        </div>
        <span className={`badge ${done ? "badge-success" : "badge-info"}`}>{materialHint(local)}</span>
      </div>

      {m.material_type === "video" && <UploadedVideo material={m} onBeat={(p, d) => post("progress", { position: p, duration: d })} />}
      {m.material_type === "external_video" && m.provider === "direct" && (
        <TrackedVideo src={m.external_url} onBeat={(p, d) => post("progress", { position: p, duration: d })} />
      )}
      {m.material_type === "external_video" && m.provider === "youtube" && (
        <YouTubeVideo material={m} onBeat={(p, d) => post("progress", { position: p, duration: d })} />
      )}
      {m.material_type === "external_video" && m.provider === "vimeo" && (
        <div style={{ position: "relative", paddingTop: "56.25%" }}>
          <iframe src={embedUrl(m)} title={m.title} allow="fullscreen; picture-in-picture" allowFullScreen
                  referrerPolicy="strict-origin-when-cross-origin" sandbox="allow-scripts allow-same-origin allow-presentation"
                  style={{ position: "absolute", inset: 0, width: "100%", height: "100%", border: 0, borderRadius: 8 }} />
        </div>
      )}
      {m.material_type === "external_video" && (
        <div className="text-[12px] mt-2">
          Video not playing?{" "}
          <a href={m.external_url} target="_blank" rel="noopener noreferrer" className="text-[var(--primary)]">
            Open the original <i className="ti ti-external-link" />
          </a>
        </div>
      )}

      {m.material_type === "document" && (m.file_format === "pdf" ? (
        <PdfFrame materialId={m.id} title={m.title} />
      ) : (
        <div className="text-[13px] py-4">
          {m.file_format.toUpperCase()} files open in PowerPoint / Word.{" "}
          <a href={fileUrl(m.id)} download className="btn btn-ghost" style={{ marginLeft: 8 }}>
            <i className="ti ti-download" /> Download
          </a>
        </div>
      ))}

      {!done && canConfirm(local) && !disabled && (
        <div style={{ display: "flex", justifyContent: "flex-end", alignItems: "center", gap: 10, marginTop: 12 }}>
          {wait > 0 && <span className="text-[12px] text-[var(--on-variant)]">Available in {formatDuration(wait)}</span>}
          <button className="btn btn-filled" onClick={confirm} disabled={busy || wait > 0}>
            {m.material_type === "document" ? "I have read this" : "I have watched this"}
          </button>
        </div>
      )}
    </div>
  );
}

// The app sends X-Frame-Options: DENY, so a PDF is fetched (access-checked,
// same origin) and shown from a local blob: URL — as DocPreviewModal does.
export function PdfFrame({ materialId, title }: { materialId: string; title: string }) {
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let created: string | null = null;
    let alive = true;
    clientApi.get(API.training.materialFile(materialId), { responseType: "blob", timeout: 60000 })
      .then(r => {
        if (!alive) return;
        created = URL.createObjectURL(new Blob([r.data as Blob], { type: "application/pdf" }));
        setUrl(created);
      })
      .catch(() => { if (alive) setFailed(true); });
    return () => { alive = false; if (created) URL.revokeObjectURL(created); };
  }, [materialId]);
  if (failed) {
    return (
      <div className="alert alert-error">
        The document could not be shown. <a href={fileUrl(materialId)} download>Download it</a> instead.
      </div>
    );
  }
  if (!url) return <div className="text-[13px] text-[var(--on-variant)] py-6">Loading document…</div>;
  return (
    <iframe src={url} title={title}
            style={{ width: "100%", height: "70vh", border: "1px solid var(--outline-v)", borderRadius: 8 }} />
  );
}

// Returns a callback that never changes identity. The latest onBeat is kept in
// a ref: if `beat` changed with every progress response, the YouTube player
// (created in an effect that depends on it) would be destroyed and rebuilt —
// stopping playback each time progress was saved.
function useHeartbeat(onBeat: (position: number, duration: number | null) => Promise<unknown>) {
  const last = useRef(0);
  const latest = useRef(onBeat);
  useEffect(() => { latest.current = onBeat; }, [onBeat]);
  return useCallback((position: number, duration: number | null, force = false) => {
    const now = Date.now();
    if (!force && now - last.current < HEARTBEAT_MS) return;
    last.current = now;
    latest.current(position, duration && Number.isFinite(duration) ? duration : null).catch(() => undefined);
  }, []);
}

/** On a playback error: ask for a new link (true = a new src is coming), or give up (false). */
type VideoRecover = () => Promise<boolean>;

function TrackedVideo({ src, onBeat, onRecover, onPlaying, startAt }: {
  src: string; onBeat: (p: number, d: number | null) => Promise<unknown>;
  onRecover?: VideoRecover; onPlaying?: () => void;
  /** Continue from here (e.g. after the HLS stream fell back to this MP4). */
  startAt?: { time: number; playing: boolean };
}) {
  const beat = useHeartbeat(onBeat);
  const [failed, setFailed] = useState(false);
  // While a new link loads, progress is not reported (the element briefly reads position 0),
  // then playback continues from the last good position.
  const recovering = useRef(!!startAt && startAt.time > 0);
  const lastGood = useRef(startAt ?? { time: 0, playing: false });
  const report = (v: HTMLVideoElement, force = false) => {
    if (recovering.current) return;
    lastGood.current = { time: v.currentTime, playing: !v.paused };
    beat(v.currentTime, v.duration, force);
  };
  if (failed) return <div className="alert alert-error">This video could not be played.</div>;
  return (
    <video src={src} controls controlsList="nodownload" preload="metadata" playsInline
           style={{ width: "100%", maxHeight: "70vh", borderRadius: 8, background: "#000" }}
           onPlay={e => report(e.currentTarget, true)}
           onPlaying={() => { if (!recovering.current) onPlaying?.(); }}
           onTimeUpdate={e => report(e.currentTarget)}
           onPause={e => report(e.currentTarget, true)}
           onEnded={e => report(e.currentTarget, true)}
           onLoadedMetadata={e => {
             if (!recovering.current) return;
             const v = e.currentTarget;
             const { time, playing } = lastGood.current;
             v.currentTime = resumePosition(time, Number.isFinite(v.duration) ? v.duration : null);
             recovering.current = false;
             if (playing) v.play().catch(() => undefined);
           }}
           onError={async () => {
             if (onRecover && !recovering.current) {
               recovering.current = true;
               if (await onRecover()) return;          // a new link is on its way
               recovering.current = false;
             }
             setFailed(true);
           }}
           onContextMenu={e => e.preventDefault()} />
  );
}

/**
 * The playback source of an uploaded video. MinIO links are signed and expire, so `recover`
 * fetches a fresh one — at most MAX_VIDEO_REFRESHES times in a row without playback in between.
 * Cloudinary videos behave as before (stream through the API if no signed link is available).
 */
export function useVideoSource(material: Material) {
  const [state, setState] = useState<{ src: string | null; error: string; hls: VideoHls | null }>(
    { src: null, error: "", hls: null });
  const failures = useRef(0);
  const alive = useRef(true);
  const minio = material.video_storage === "minio";

  const load = useCallback(async () => {
    try {
      const r = await clientApi.get<{ data: { url: string | null; hls?: VideoHls | null } }>(
        API.training.videoSource(material.id));
      if (alive.current) setState({ src: r.data.data.url || fileUrl(material.id), error: "", hls: r.data.data.hls ?? null });
    } catch (e) {
      if (!alive.current) return;
      setState(minio ? { src: null, error: apiError(e, "The video could not be loaded. Please try again."), hls: null }
                     : { src: fileUrl(material.id), error: "", hls: null });
    }
  }, [material.id, minio]);

  useEffect(() => {
    alive.current = true;
    load();
    return () => { alive.current = false; };
  }, [load]);

  const recover = useCallback<VideoRecover>(async () => {
    if (!shouldRefreshVideo(failures.current, material.video_storage)) return false;
    failures.current += 1;
    await load();
    return true;
  }, [load, material.video_storage]);

  const played = useCallback(() => { failures.current = 0; }, []);
  const retry = useCallback(() => {
    failures.current = 0;
    setState({ src: null, error: "", hls: null });
    load();
  }, [load]);

  // Before an HLS stream is reloaded: renews the sign-in (clientApi refreshes an expired session,
  // which the player's own playlist requests can't do) without replacing the current source.
  const renewSession = useCallback(async () => {
    await clientApi.get(API.training.videoSource(material.id)).catch(() => undefined);
  }, [material.id]);

  return { ...state, recover, played, retry, renewSession };
}

/** A ready HLS stream offered by the server (video-source `hls`). */
interface VideoHls { qualities: string[] }

export function VideoLoadError({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div className="alert alert-error" style={{ display: "flex", alignItems: "center", gap: 12 }}>
      <span style={{ flex: 1 }}>{message}</span>
      <button type="button" className="btn btn-outline btn-sm" onClick={onRetry}>Try again</button>
    </div>
  );
}

function UploadedVideo({ material, onBeat }: { material: Material; onBeat: (p: number, d: number | null) => Promise<unknown> }) {
  const { src, hls, error, recover, played, retry, renewSession } = useVideoSource(material);
  // Set once the stream can't be played: the MP4 continues from the same position.
  const [fallback, setFallback] = useState<{ time: number; playing: boolean } | null>(null);
  if (error) return <VideoLoadError message={error} onRetry={retry} />;
  if (!src) return <div className="text-[13px] text-[var(--on-variant)] py-6">Loading video…</div>;
  if (hls && !fallback) {
    return <HlsVideo materialId={material.id} onBeat={onBeat} renewSession={renewSession} onFallback={setFallback} />;
  }
  return <TrackedVideo src={src} onBeat={onBeat} onRecover={recover} onPlaying={played} startAt={fallback ?? undefined} />;
}

// hls.js settings: start at the lowest quality (levels are sorted by bitrate) and adapt; a modest
// forward buffer; bounded retries per request (expired links are handled by reloading the stream).
const HLS_CONFIG = {
  startLevel: 0,
  maxBufferLength: 30,
  maxMaxBufferLength: 60,
  backBufferLength: 30,
  fragLoadPolicy: { default: {
    maxTimeToFirstByteMs: 10_000, maxLoadTimeMs: 60_000,
    timeoutRetry: { maxNumRetry: 3, retryDelayMs: 1_000, maxRetryDelayMs: 8_000 },
    errorRetry: { maxNumRetry: 3, retryDelayMs: 1_000, maxRetryDelayMs: 8_000 },
  } },
  playlistLoadPolicy: { default: {
    maxTimeToFirstByteMs: 10_000, maxLoadTimeMs: 20_000,
    timeoutRetry: { maxNumRetry: 2, retryDelayMs: 1_000, maxRetryDelayMs: 4_000 },
    errorRetry: { maxNumRetry: 2, retryDelayMs: 1_000, maxRetryDelayMs: 4_000 },
  } },
};

/**
 * Adaptive HLS playback of an uploaded video. Progress is reported exactly like the MP4 player
 * (the server decides what counts as watched). The player is created once per material: progress
 * responses never rebuild it. Expired links / session → the stream is reloaded at the same position
 * (at most MAX_HLS_RECOVERIES times in a row without playback); anything unrecoverable → onFallback
 * with the position, and the MP4 takes over.
 */
function HlsVideo({ materialId, onBeat, renewSession, onFallback }: {
  materialId: string;
  onBeat: (p: number, d: number | null) => Promise<unknown>;
  renewSession: () => Promise<void>;
  onFallback: (at: { time: number; playing: boolean }) => void;
}) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const hlsRef = useRef<HlsType | null>(null);
  const beat = useHeartbeat(onBeat);
  const [levels, setLevels] = useState<QualityOption[]>([]);
  const [quality, setQuality] = useState(-1);
  const [autoLabel, setAutoLabel] = useState("");
  const recovering = useRef(false);
  const lastGood = useRef({ time: 0, playing: false });
  const recoveries = useRef(0);
  const selectedLevel = useRef(-1);
  const latest = useRef({ renewSession, onFallback });
  useEffect(() => { latest.current = { renewSession, onFallback }; }, [renewSession, onFallback]);

  useEffect(() => {
    const video = videoRef.current;
    if (!video) return;
    let alive = true;
    let native = false;
    let attempt = 0;
    let HlsClass: typeof HlsType | null = null;

    const fallback = () => {
      if (!alive) return;
      alive = false;
      hlsRef.current?.destroy();
      hlsRef.current = null;
      latest.current.onFallback({ ...lastGood.current });
    };

    const start = (startPosition: number) => {
      if (!HlsClass) return;
      const Hls = HlsClass;
      hlsRef.current?.destroy();
      const hls = new Hls({ ...HLS_CONFIG, startPosition: startPosition > 0 ? startPosition : -1 });
      hlsRef.current = hls;
      let mediaErrors = 0;
      hls.on(Hls.Events.MANIFEST_PARSED, (_e, data: { levels: Level[] }) => {
        setLevels(qualityMenu(data.levels));
        if (selectedLevel.current >= 0 && selectedLevel.current < data.levels.length) hls.nextLevel = selectedLevel.current;
      });
      hls.on(Hls.Events.LEVEL_SWITCHED, (_e, data: { level: number }) => {
        const l = hls.levels[data.level];
        if (l) setAutoLabel(`${Math.min(l.width, l.height)}p`);
      });
      hls.on(Hls.Events.FRAG_BUFFERED, () => { mediaErrors = 0; });
      hls.on(Hls.Events.ERROR, (_e, data: ErrorData) => {
        if (!alive) return;
        const code = data.response?.code;
        if (code === 404) { fallback(); return; }          // stream switched off / removed: play the MP4
        if (isExpiredLinkStatus(code)) { void reload(); return; }
        if (!data.fatal) return;
        if (data.type === Hls.ErrorTypes.MEDIA_ERROR && mediaErrors < 1) {
          mediaErrors += 1;
          hls.recoverMediaError();
        } else if (data.type === Hls.ErrorTypes.NETWORK_ERROR) {
          void reload();
        } else {
          fallback();
        }
      });
      hls.loadSource(hlsMasterUrl(materialId));
      hls.attachMedia(video);
    };

    // Reload the stream where it was (fresh signed links), after renewing the sign-in.
    const reload = async () => {
      if (recovering.current || !alive) return;
      if (recoveries.current >= MAX_HLS_RECOVERIES) { fallback(); return; }
      recoveries.current += 1;
      recovering.current = true;
      const { time } = lastGood.current;
      await latest.current.renewSession();
      if (!alive) return;
      if (native) {
        attempt += 1;
        video.src = hlsMasterUrl(materialId, attempt);
        video.load();
      } else {
        start(time);
      }
    };

    (async () => {
      try {
        const mod = await import("hls.js");
        if (!alive) return;
        HlsClass = mod.default;
        if (HlsClass.isSupported()) {
          start(0);
        } else if (video.canPlayType("application/vnd.apple.mpegurl")) {
          native = true;                                  // Safari / iOS without MSE: built-in HLS
          video.src = hlsMasterUrl(materialId);
        } else {
          fallback();
        }
      } catch {
        fallback();                                       // the player script could not load
      }
    })();

    const onNativeError = () => { if (native && alive) void reload(); };
    video.addEventListener("error", onNativeError);
    return () => {
      alive = false;
      video.removeEventListener("error", onNativeError);
      hlsRef.current?.destroy();
      hlsRef.current = null;
    };
  }, [materialId]);

  const report = (v: HTMLVideoElement, force = false) => {
    if (recovering.current) return;
    lastGood.current = { time: v.currentTime, playing: !v.paused };
    beat(v.currentTime, v.duration, force);
  };

  // Once the reloaded stream is ready again: back to the last good position, resume if it was playing.
  const resumeAfterReload = (v: HTMLVideoElement) => {
    if (!recovering.current) return;
    const { time, playing } = lastGood.current;
    if (Math.abs(v.currentTime - time) > 1) v.currentTime = resumePosition(time, Number.isFinite(v.duration) ? v.duration : null);
    recovering.current = false;
    if (playing) v.play().catch(() => undefined);
  };

  function chooseQuality(value: number) {
    setQuality(value);
    selectedLevel.current = value;
    const hls = hlsRef.current;
    if (hls) hls.nextLevel = value;                       // -1 = automatic
  }

  return (
    <div>
      <video ref={videoRef} controls controlsList="nodownload" preload="metadata" playsInline
             data-testid="hls-video"
             style={{ width: "100%", maxHeight: "70vh", borderRadius: 8, background: "#000" }}
             onPlay={e => report(e.currentTarget, true)}
             onPlaying={() => { if (!recovering.current) recoveries.current = 0; }}
             onTimeUpdate={e => report(e.currentTarget)}
             onPause={e => report(e.currentTarget, true)}
             onEnded={e => report(e.currentTarget, true)}
             onLoadedMetadata={e => resumeAfterReload(e.currentTarget)}
             onCanPlay={e => resumeAfterReload(e.currentTarget)}
             onContextMenu={e => e.preventDefault()} />
      {levels.length > 2 && (
        <div style={{ display: "flex", justifyContent: "flex-end", alignItems: "center", gap: 8, marginTop: 6 }}>
          <label htmlFor={`q-${materialId}`} className="text-[12px] text-[var(--on-variant)]">Quality</label>
          <select id={`q-${materialId}`} className="field-input" style={{ width: "auto", padding: "4px 8px", fontSize: 12 }}
                  value={quality} onChange={e => chooseQuality(Number(e.target.value))}>
            {levels.map(o => (
              <option key={o.value} value={o.value}>
                {o.value === -1 && quality === -1 && autoLabel ? `Auto (${autoLabel})` : o.label}
              </option>
            ))}
          </select>
        </div>
      )}
    </div>
  );
}

function YouTubeVideo({ material, onBeat }: { material: Material; onBeat: (p: number, d: number | null) => Promise<unknown> }) {
  const holder = useRef<HTMLDivElement>(null);
  const beat = useHeartbeat(onBeat);
  const [failed, setFailed] = useState("");

  useEffect(() => {
    let player: YTPlayer | null = null;
    let timer: ReturnType<typeof setInterval> | null = null;
    let alive = true;
    loadYouTubeApi().then(YT => {
      if (!alive || !holder.current) return;
      const el = document.createElement("div");
      holder.current.appendChild(el);
      player = new YT.Player(el, {
        host: "https://www.youtube-nocookie.com",
        videoId: material.embed_id,
        width: "100%", height: "100%",
        playerVars: { rel: 0, modestbranding: 1, playsinline: 1 },
        events: {
          onStateChange: (ev: { data: number }) => {
            if (!player) return;
            if (ev.data === YT.PlayerState.PLAYING) {
              beat(player.getCurrentTime(), player.getDuration(), true);
              if (!timer) timer = setInterval(() => player && beat(player.getCurrentTime(), player.getDuration()), 2000);
            } else {
              if (timer) { clearInterval(timer); timer = null; }
              if (ev.data === YT.PlayerState.PAUSED || ev.data === YT.PlayerState.ENDED)
                beat(player.getCurrentTime(), player.getDuration(), true);
            }
          },
          onError: () => setFailed("This video can't be played here (it may not allow embedding)."),
        },
      });
    }).catch(() => setFailed("The YouTube player could not load."));
    return () => {
      alive = false;
      if (timer) clearInterval(timer);
      player?.destroy();
    };
  }, [material.embed_id, beat]);

  if (failed) return <div className="alert alert-error">{failed}</div>;
  return (
    <div style={{ position: "relative", paddingTop: "56.25%" }}>
      <div ref={holder} style={{ position: "absolute", inset: 0 }} className="yt-holder" />
    </div>
  );
}
