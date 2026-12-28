"use client";

// The employee's own crop step for a profile photo (ProfilePhotoModal): drag the photo to
// position it, zoom with the slider or the mouse wheel. The round guide shows how the photo
// appears as an avatar; the whole square is saved. All maths lives in lib/photoFit (tested).
import { useEffect, useRef, useState } from "react";
import {
  CROP_MAX_ZOOM, type CropRect, type CropView,
  clampCrop, cropRect, cropScale, initialCrop, zoomCrop,
} from "@/lib/photoFit";

const VIEW = 260; // frame size in px

interface PhotoCropperProps {
  src:       string;                       // object URL of the chosen / captured photo
  busy?:     boolean;
  error?:    string | null;
  backLabel: string;
  onBack:    () => void;
  onDone:    (crop: CropRect) => void;
}

export default function PhotoCropper({ src, busy, error, backLabel, onBack, onDone }: PhotoCropperProps) {
  const [size, setSize] = useState<{ w: number; h: number } | null>(null);
  const [view, setView] = useState<CropView>({ zoom: 1, x: 0, y: 0 });
  const [loadError, setLoadError] = useState(false);
  const drag = useRef<{ id: number; px: number; py: number; x: number; y: number } | null>(null);
  const frameRef = useRef<HTMLDivElement | null>(null);

  // A new photo starts centred at zoom 1 (the size is known once the <img> loads).
  useEffect(() => { setSize(null); setLoadError(false); }, [src]);

  function handleLoad(e: React.SyntheticEvent<HTMLImageElement>) {
    const { naturalWidth: w, naturalHeight: h } = e.currentTarget;
    if (!w || !h) { setLoadError(true); return; }
    setSize({ w, h });
    setView(initialCrop(w, h, VIEW));
  }

  function onPointerDown(e: React.PointerEvent<HTMLDivElement>) {
    if (!size || busy) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    drag.current = { id: e.pointerId, px: e.clientX, py: e.clientY, x: view.x, y: view.y };
  }
  function onPointerMove(e: React.PointerEvent<HTMLDivElement>) {
    const d = drag.current;
    if (!d || d.id !== e.pointerId || !size) return;
    setView(v => clampCrop(size.w, size.h, VIEW, { zoom: v.zoom, x: d.x + e.clientX - d.px, y: d.y + e.clientY - d.py }));
  }
  function onPointerUp(e: React.PointerEvent<HTMLDivElement>) {
    if (drag.current?.id === e.pointerId) drag.current = null;
  }

  // Mouse-wheel zoom around the pointer. React's onWheel is passive, so attach it natively
  // to be allowed to stop the modal from scrolling.
  useEffect(() => {
    const el = frameRef.current;
    if (!el || !size) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      if (busy) return;
      const r = el.getBoundingClientRect();
      setView(v => zoomCrop(size.w, size.h, VIEW, v, v.zoom * (e.deltaY < 0 ? 1.1 : 1 / 1.1), e.clientX - r.left, e.clientY - r.top));
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, [size, busy]);

  const scale = size ? cropScale(size.w, size.h, VIEW, view.zoom) : 0;
  const setZoom = (z: number) => size && setView(v => zoomCrop(size.w, size.h, VIEW, v, z));

  return (
    <div className="flex flex-col items-center">
      <p className="text-sm mb-3 text-center" style={{ color: "var(--on-variant)" }}>
        Drag to position your photo and use the slider to zoom.
      </p>
      <div
        ref={frameRef}
        className="select-none"
        style={{
          position: "relative", overflow: "hidden", borderRadius: 12, width: VIEW, height: VIEW,
          background: "#111", touchAction: "none", cursor: busy ? "default" : "grab",
        }}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerUp}
      >
        {/* eslint-disable-next-line @next/next/no-img-element -- transient blob: preview URL, not a static/remote asset next/image can optimise */}
        <img
          src={src}
          alt="Photo to crop"
          draggable={false}
          onLoad={handleLoad}
          onError={() => setLoadError(true)}
          style={{
            position: "absolute", left: 0, top: 0, maxWidth: "none",
            width: size ? size.w * scale : undefined, height: size ? size.h * scale : undefined,
            transform: `translate(${view.x}px, ${view.y}px)`,
            visibility: size ? "visible" : "hidden",
            pointerEvents: "none",
          }}
        />
        {/* Round avatar guide: the area outside the circle is dimmed. */}
        <div
          aria-hidden
          style={{
            position: "absolute", inset: 0, borderRadius: "50%", pointerEvents: "none",
            boxShadow: "0 0 0 9999px rgba(0,0,0,0.45)", border: "2px solid rgba(255,255,255,0.9)",
          }}
        />
      </div>

      <div className="flex items-center gap-2 mt-4" style={{ width: VIEW }}>
        <i className="ti ti-zoom-out" style={{ color: "var(--on-variant)" }} />
        <input
          type="range" min={1} max={CROP_MAX_ZOOM} step={0.01} value={view.zoom}
          aria-label="Zoom"
          disabled={!size || busy}
          onChange={e => setZoom(Number(e.target.value))}
          className="flex-1"
          suppressHydrationWarning
        />
        <i className="ti ti-zoom-in" style={{ color: "var(--on-variant)" }} />
      </div>

      {(loadError || error) && (
        <p className="text-sm mt-3 text-center" style={{ color: "var(--error)" }}>
          {loadError ? "This photo could not be read. Please choose another JPG or PNG photo." : error}
        </p>
      )}

      <div className="flex gap-3 mt-4">
        <button className="btn btn-ghost btn-sm" suppressHydrationWarning onClick={onBack} disabled={busy}>
          {backLabel}
        </button>
        <button
          className="btn btn-primary btn-sm" suppressHydrationWarning
          disabled={!size || busy}
          onClick={() => size && onDone(cropRect(size.w, size.h, VIEW, view))}
        >
          {busy ? <><i className="ti ti-loader-2 animate-spin" /> Saving…</> : <>Use This Photo</>}
        </button>
      </div>
    </div>
  );
}
