"use client";

// State and gestures for the manual profile photo crop: drag to move, slider / wheel to zoom, arrow keys to nudge, reset to the automatic
// (centred) crop, and export of the framed square as a JPEG file. The maths is in lib/photoCrop.ts.

import { useCallback, useEffect, useMemo, useState, type KeyboardEvent, type PointerEvent, type SyntheticEvent } from "react";
import { tr } from "@/lib/i18n/tr";
import {
  centredOffset, clampOffset, clampZoom, coverScale, sourceRect, zoomAroundCentre, MIN_ZOOM,
  type Offset, type Size,
} from "@/lib/photoCrop";

export const CROP_BOX = 280;          // the crop frame on screen, in pixels
const OUTPUT_SIZE = 512;              // the exported square, in pixels
const NUDGE = 10;                     // pixels moved by one arrow key press
const OUTPUT_QUALITY = 0.92;

interface UsePhotoCropper {
  imageUrl: string | null;
  size: Size | null;
  scale: number;
  zoom: number;
  offset: Offset;
  error: string | null;
  setImage: (element: HTMLImageElement | null) => void;
  onImageLoad: (event: SyntheticEvent<HTMLImageElement>) => void;
  setZoom: (zoom: number) => void;
  reset: () => void;
  pointer: { onPointerDown: (e: PointerEvent) => void; onPointerMove: (e: PointerEvent) => void; onPointerUp: (e: PointerEvent) => void };
  onKeyDown: (e: KeyboardEvent) => void;
  onWheel: (deltaY: number) => void;
  exportFile: () => Promise<File | null>;
  rotate: (quarterTurns: 1 | -1) => Promise<void>;
}

export function usePhotoCropper(file: File): UsePhotoCropper {
  // The photo being framed. Starts as the chosen file; a 90 degree turn replaces it with a rotated copy. The cropper is remounted for a new
  // chosen photo, so this never needs to follow the prop.
  const [working, setWorking] = useState<File>(file);
  const [image, setImage] = useState<HTMLImageElement | null>(null);       // set through a callback ref on the <img>
  const [imageUrl, setImageUrl] = useState<string | null>(null);
  const [size, setSize] = useState<Size | null>(null);
  const [zoom, setZoomState] = useState(MIN_ZOOM);
  const [offset, setOffset] = useState<Offset>({ x: 0, y: 0 });
  const [error, setError] = useState<string | null>(null);
  const [drag, setDrag] = useState<{ pointerId: number; startX: number; startY: number; origin: Offset } | null>(null);

  useEffect(() => {
    const url = URL.createObjectURL(working);
    setImageUrl(url);
    setSize(null);
    setZoomState(MIN_ZOOM);
    return () => URL.revokeObjectURL(url);
  }, [working]);

  const base = useMemo(() => (size ? coverScale(size, CROP_BOX) : 1), [size]);
  const scale = base * zoom;

  const onImageLoad = useCallback((event: SyntheticEvent<HTMLImageElement>) => {
    const loaded = event.currentTarget;
    if (!loaded.naturalWidth) return;
    const natural = { width: loaded.naturalWidth, height: loaded.naturalHeight };
    setSize(natural);
    setOffset(centredOffset(natural, CROP_BOX, coverScale(natural, CROP_BOX)));       // start with the automatic (centred) crop
  }, []);

  const setZoom = useCallback((value: number) => {
    if (!size) return;
    const next = clampZoom(value);
    setOffset(current => zoomAroundCentre(current, size, CROP_BOX, base * zoom, base * next));
    setZoomState(next);
  }, [base, size, zoom]);

  const reset = useCallback(() => {
    if (!size) return;
    setZoomState(MIN_ZOOM);
    setOffset(centredOffset(size, CROP_BOX, base));
  }, [base, size]);

  const move = useCallback((next: Offset) => { if (size) setOffset(clampOffset(next, size, CROP_BOX, scale)); }, [scale, size]);

  const pointer = {
    onPointerDown: (e: PointerEvent) => {
      (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
      setDrag({ pointerId: e.pointerId, startX: e.clientX, startY: e.clientY, origin: offset });
    },
    onPointerMove: (e: PointerEvent) => {
      if (drag && drag.pointerId === e.pointerId) move({ x: drag.origin.x + e.clientX - drag.startX, y: drag.origin.y + e.clientY - drag.startY });
    },
    onPointerUp: (e: PointerEvent) => { if (drag?.pointerId === e.pointerId) setDrag(null); },
  };

  const onKeyDown = (e: KeyboardEvent) => {
    const step = { ArrowLeft: [NUDGE, 0], ArrowRight: [-NUDGE, 0], ArrowUp: [0, NUDGE], ArrowDown: [0, -NUDGE] }[e.key];
    if (!step) return;
    e.preventDefault();
    move({ x: offset.x + step[0], y: offset.y + step[1] });
  };

  const onWheel = (deltaY: number) => setZoom(zoom - deltaY / 600);

  const exportFile = useCallback(async (): Promise<File | null> => {
    if (!image || !size) return null;
    const rect = sourceRect(offset, CROP_BOX, scale);
    const canvas = document.createElement("canvas");
    canvas.width = OUTPUT_SIZE;
    canvas.height = OUTPUT_SIZE;
    const context = canvas.getContext("2d");
    if (!context) { setError(tr("Could not prepare the cropped photo. Please try again.")); return null; }
    context.fillStyle = "#fff";           // a transparent PNG would otherwise turn black in a JPEG
    context.fillRect(0, 0, OUTPUT_SIZE, OUTPUT_SIZE);
    context.drawImage(image, rect.x, rect.y, rect.size, rect.size, 0, 0, OUTPUT_SIZE, OUTPUT_SIZE);
    const blob = await new Promise<Blob | null>(resolve => canvas.toBlob(resolve, "image/jpeg", OUTPUT_QUALITY));
    if (!blob) { setError(tr("Could not prepare the cropped photo. Please try again.")); return null; }
    setError(null);
    return new File([blob], "profile-photo.jpg", { type: "image/jpeg" });
  }, [image, offset, scale, size]);

  const rotate = useCallback(async (quarterTurns: 1 | -1): Promise<void> => {
    if (!image || !size) return;
    const canvas = document.createElement("canvas");
    canvas.width = size.height;
    canvas.height = size.width;
    const context = canvas.getContext("2d");
    if (!context) { setError(tr("Could not prepare the cropped photo. Please try again.")); return; }
    context.translate(canvas.width / 2, canvas.height / 2);
    context.rotate((quarterTurns * Math.PI) / 2);
    context.drawImage(image, -size.width / 2, -size.height / 2);
    const blob = await new Promise<Blob | null>(resolve => canvas.toBlob(resolve, "image/jpeg", OUTPUT_QUALITY));
    if (!blob) { setError(tr("Could not prepare the cropped photo. Please try again.")); return; }
    setError(null);
    setWorking(new File([blob], "profile-photo.jpg", { type: "image/jpeg" }));
  }, [image, size]);

  return { imageUrl, size, scale, zoom, offset, error, setImage, onImageLoad, setZoom, reset, pointer, onKeyDown, onWheel, exportFile, rotate };
}
