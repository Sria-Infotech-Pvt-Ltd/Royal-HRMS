"use client";

// Manual crop for a profile photo. The photo starts in the automatic (centred) position; drag it, zoom with the slider, the +/- buttons or the
// mouse wheel, turn it by 90 degrees, or nudge it with the arrow keys until the face sits where you want. The guide shows how the photo will
// appear (circle on avatars and ID cards, or square), and the live previews below the frame show the exact result.

import { useState } from "react";
import { CROP_BOX, usePhotoCropper } from "@/hooks/usePhotoCropper";
import { useT } from "@/hooks/useI18n";
import { MAX_ZOOM, MIN_ZOOM } from "@/lib/photoCrop";

interface PhotoCropperProps {
  file: File;
  onCropped: (file: File) => void;
  onCancel: () => void;
}

type Shape = "circle" | "square";

const PREVIEW_SIZE = 56;
const ZOOM_STEP = 0.25;
const CORNERS = [
  { top: -1, left: -1, borderTop: true, borderLeft: true },
  { top: -1, right: -1, borderTop: true, borderRight: true },
  { bottom: -1, left: -1, borderBottom: true, borderLeft: true },
  { bottom: -1, right: -1, borderBottom: true, borderRight: true },
] as const;
const BRACKET = "3px solid #fff";

function IconButton({ icon, label, onClick, isDisabled }: { icon: string; label: string; onClick: () => void; isDisabled: boolean }) {
  return (
    <button
      type="button" aria-label={label} title={label} onClick={onClick} disabled={isDisabled}
      className="flex items-center justify-center rounded-lg transition-colors"
      style={{ width: 34, height: 34, border: "1px solid var(--outline-variant, #ddd)", background: "var(--surface)", color: "var(--primary)", opacity: isDisabled ? 0.45 : 1, cursor: isDisabled ? "not-allowed" : "pointer" }}
    >
      <i className={`ti ${icon} text-[17px]`} aria-hidden />
    </button>
  );
}

export default function PhotoCropper({ file, onCropped, onCancel }: PhotoCropperProps) {
  const t = useT();
  const { setImage, imageUrl, size, scale, zoom, offset, error, onImageLoad, setZoom, reset, pointer, onKeyDown, onWheel, exportFile, rotate } = usePhotoCropper(file);
  const [isWorking, setIsWorking] = useState(false);
  const [shape, setShape] = useState<Shape>("circle");
  const isReady = size !== null;
  const isBusy = !isReady || isWorking;
  const previewRatio = PREVIEW_SIZE / CROP_BOX;

  async function apply() {
    setIsWorking(true);
    const cropped = await exportFile();
    setIsWorking(false);
    if (cropped) onCropped(cropped);
  }

  async function turn(quarterTurns: 1 | -1) {
    setIsWorking(true);
    await rotate(quarterTurns);
    setIsWorking(false);
  }

  const guideRadius = shape === "circle" ? "50%" : "6px";

  return (
    <div className="flex flex-col items-center">
      <p className="text-[14px] font-semibold mb-0.5">{t("Adjust your photo")}</p>
      <p className="text-[12px] mb-3 text-center" style={{ color: "var(--on-variant)" }}>{t("Drag the photo to position it, and use the slider to zoom.")}</p>

      <div
        role="application"
        tabIndex={0}
        aria-label={t("Photo crop area. Drag or use the arrow keys to move the photo.")}
        className="relative overflow-hidden rounded-xl select-none shadow-md"
        style={{ width: CROP_BOX, height: CROP_BOX, background: "#111", touchAction: "none", cursor: "grab" }}
        {...pointer}
        onKeyDown={onKeyDown}
        onWheel={event => onWheel(event.deltaY)}
      >
        {imageUrl && (
          // eslint-disable-next-line @next/next/no-img-element -- transient blob: URL being cropped, not an asset next/image can optimise
          <img
            ref={setImage} src={imageUrl} alt="" draggable={false} onLoad={onImageLoad}
            style={{
              position: "absolute", left: 0, top: 0, maxWidth: "none", pointerEvents: "none",
              width: size ? size.width * scale : undefined, height: size ? size.height * scale : undefined,
              transform: `translate(${offset.x}px, ${offset.y}px)`, visibility: isReady ? "visible" : "hidden",
            }}
          />
        )}
        {!isReady && <div className="absolute inset-0 flex items-center justify-center text-white text-[12px]">{t("Loading photo…")}</div>}
        {/* The dimmed outside, the shape guide, a rule-of-thirds grid and corner brackets: all purely visual. */}
        <div aria-hidden style={{ position: "absolute", inset: 0, borderRadius: guideRadius, border: "2px solid rgba(255,255,255,0.95)", boxShadow: "0 0 0 999px rgba(0,0,0,0.45)", pointerEvents: "none", transition: "border-radius 0.2s" }} />
        <div aria-hidden style={{ position: "absolute", inset: 0, pointerEvents: "none", opacity: 0.35, backgroundImage: "linear-gradient(to right, transparent calc(33.3% - 0.5px), #fff calc(33.3% - 0.5px), #fff calc(33.3% + 0.5px), transparent calc(33.3% + 0.5px), transparent calc(66.6% - 0.5px), #fff calc(66.6% - 0.5px), #fff calc(66.6% + 0.5px), transparent calc(66.6% + 0.5px)), linear-gradient(to bottom, transparent calc(33.3% - 0.5px), #fff calc(33.3% - 0.5px), #fff calc(33.3% + 0.5px), transparent calc(33.3% + 0.5px), transparent calc(66.6% - 0.5px), #fff calc(66.6% - 0.5px), #fff calc(66.6% + 0.5px), transparent calc(66.6% + 0.5px))" }} />
        {CORNERS.map((corner, index) => (
          <span
            key={index} aria-hidden
            style={{
              position: "absolute", width: 22, height: 22, pointerEvents: "none", borderRadius: 4,
              top: "top" in corner ? corner.top : undefined, bottom: "bottom" in corner ? corner.bottom : undefined,
              left: "left" in corner ? corner.left : undefined, right: "right" in corner ? corner.right : undefined,
              borderTop: "borderTop" in corner ? BRACKET : undefined, borderBottom: "borderBottom" in corner ? BRACKET : undefined,
              borderLeft: "borderLeft" in corner ? BRACKET : undefined, borderRight: "borderRight" in corner ? BRACKET : undefined,
            }}
          />
        ))}
      </div>

      <div className="flex items-center justify-between mt-3" style={{ width: CROP_BOX }}>
        <div className="flex gap-2">
          <IconButton icon="ti-rotate-2" label={t("Rotate left")} onClick={() => void turn(-1)} isDisabled={isBusy} />
          <IconButton icon="ti-rotate-clockwise-2" label={t("Rotate right")} onClick={() => void turn(1)} isDisabled={isBusy} />
        </div>
        <div className="flex rounded-lg overflow-hidden" role="group" aria-label={t("Crop shape")} style={{ border: "1px solid var(--outline-variant, #ddd)" }}>
          {(["circle", "square"] as const).map(option => (
            <button
              key={option} type="button" aria-pressed={shape === option} onClick={() => setShape(option)}
              className="flex items-center gap-1 px-3 text-[12px] font-medium"
              style={{ height: 32, background: shape === option ? "var(--primary)" : "var(--surface)", color: shape === option ? "#fff" : "var(--primary)" }}
            >
              <i className={`ti ${option === "circle" ? "ti-circle" : "ti-square"} text-[14px]`} aria-hidden />
              {option === "circle" ? t("Circle") : t("Square")}
            </button>
          ))}
        </div>
      </div>

      <div className="flex items-center gap-2 mt-3" style={{ width: CROP_BOX }}>
        <IconButton icon="ti-minus" label={t("Zoom out")} onClick={() => setZoom(zoom - ZOOM_STEP)} isDisabled={isBusy || zoom <= MIN_ZOOM} />
        <input
          type="range" min={MIN_ZOOM} max={MAX_ZOOM} step={0.01} value={zoom} disabled={isBusy} aria-label={t("Zoom")}
          onChange={event => setZoom(Number(event.target.value))} style={{ flex: 1, accentColor: "var(--primary)" }}
        />
        <IconButton icon="ti-plus" label={t("Zoom in")} onClick={() => setZoom(zoom + ZOOM_STEP)} isDisabled={isBusy || zoom >= MAX_ZOOM} />
        <span className="text-[12px] font-semibold text-right" style={{ width: 40, color: "var(--on-variant)" }}>{Math.round(zoom * 100)}%</span>
      </div>

      {isReady && (
        <div className="flex items-center gap-3 mt-3 text-[11px]" style={{ color: "var(--on-variant)" }}>
          <span className="font-semibold uppercase tracking-wide">{t("Preview")}</span>
          {(["circle", "square"] as const).map(option => (
            <div
              key={option} aria-hidden className="relative overflow-hidden"
              style={{ width: PREVIEW_SIZE, height: PREVIEW_SIZE, borderRadius: option === "circle" ? "50%" : 8, background: "#111", outline: shape === option ? "2px solid var(--primary)" : "1px solid var(--outline-variant, #ddd)", outlineOffset: 2 }}
            >
              {/* eslint-disable-next-line @next/next/no-img-element -- transient blob: URL being cropped, not an asset next/image can optimise */}
              <img
                src={imageUrl ?? undefined} alt="" draggable={false}
                style={{ position: "absolute", left: 0, top: 0, maxWidth: "none", width: size.width * scale * previewRatio, height: size.height * scale * previewRatio, transform: `translate(${offset.x * previewRatio}px, ${offset.y * previewRatio}px)` }}
              />
            </div>
          ))}
        </div>
      )}

      {error && <p className="text-sm mt-2" role="alert" style={{ color: "var(--error)" }}>{error}</p>}
      <div className="flex gap-2 mt-4">
        <button type="button" className="btn btn-ghost btn-sm" onClick={onCancel} disabled={isWorking}>{t("Cancel")}</button>
        <button type="button" className="btn btn-ghost btn-sm" onClick={reset} disabled={isBusy}><i className="ti ti-focus-centered" aria-hidden /> {t("Reset to automatic")}</button>
        <button type="button" className="btn btn-filled btn-sm" onClick={apply} disabled={isBusy}>
          {isWorking ? <i className="ti ti-loader-2 animate-spin" aria-hidden /> : <i className="ti ti-crop" aria-hidden />} {t("Crop and Use")}
        </button>
      </div>
    </div>
  );
}
