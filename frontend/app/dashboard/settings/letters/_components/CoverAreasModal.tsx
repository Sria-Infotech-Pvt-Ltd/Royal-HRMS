"use client"

import { useRef, useState, type PointerEvent } from "react"
import Modal from "@/components/Modal"
import { useT } from "@/hooks/useI18n"
import type { CoverArea } from "@/types/letter"

interface CoverAreasModalProps {
  imageUrl: string
  covers: CoverArea[]
  /** Shown as the heading and the instructions; the defaults are for covering old text. */
  title?: string
  help?: string
  /** 1 means a single box that is replaced each time one is drawn (the name position). */
  maxBoxes?: number
  onClose: () => void
  onApply: (covers: CoverArea[]) => void
}

const MAX_COVERS = 24
const MIN_SIZE = 0.01
const clamp = (value: number) => Math.min(Math.max(value, 0), 1)

/** Draw boxes over text that is already printed in the certificate artwork; each box hides what is under it. Press Save on the design afterwards. */
export default function CoverAreasModal({ imageUrl, covers, title, help, maxBoxes = MAX_COVERS, onClose, onApply }: CoverAreasModalProps) {
  const t = useT()
  const [boxes, setBoxes] = useState<CoverArea[]>(covers)
  const [start, setStart] = useState<{ x: number; y: number } | null>(null)
  const [drag, setDrag] = useState<CoverArea | null>(null)
  const frame = useRef<HTMLDivElement>(null)

  const point = (event: PointerEvent) => {
    const rect = frame.current?.getBoundingClientRect()
    if (!rect || rect.width === 0 || rect.height === 0) return { x: 0, y: 0 }
    return { x: clamp((event.clientX - rect.left) / rect.width), y: clamp((event.clientY - rect.top) / rect.height) }
  }
  const shape = (from: { x: number; y: number }, to: { x: number; y: number }): CoverArea => ({
    x: Math.min(from.x, to.x), y: Math.min(from.y, to.y), w: Math.abs(to.x - from.x), h: Math.abs(to.y - from.y), colour: "",
  })
  const finish = (event: PointerEvent) => {
    if (start) {
      const made = shape(start, point(event))
      if (made.w >= MIN_SIZE && made.h >= MIN_SIZE) setBoxes(maxBoxes === 1 ? [made] : boxes.length < maxBoxes ? [...boxes, made] : boxes)
    }
    setStart(null); setDrag(null)
  }
  const setColour = (index: number, colour: string) => setBoxes(boxes.map((box, at) => (at === index ? { ...box, colour } : box)))
  const place = (box: CoverArea) => ({ left: `${box.x * 100}%`, top: `${box.y * 100}%`, width: `${box.w * 100}%`, height: `${box.h * 100}%` })

  return (
    <Modal title={title ?? t("Cover old text")} onClose={onClose} size="lg" scrollBody
      footer={<>
        <button type="button" className="btn btn-outline btn-sm" onClick={onClose}>{t("Cancel")}</button>
        <button type="button" className="btn btn-filled btn-sm" onClick={() => onApply(boxes)}>{t("Apply")}</button>
      </>}>
      <p style={{ fontSize: 13, color: "var(--on-variant)", marginTop: 0 }}>{help ?? t("Drag over any text that is already printed in the artwork to hide it. Each box copies the colour around it unless you pick one. Press Apply and the design is saved.")}</p>
      <div ref={frame} onPointerDown={event => { event.currentTarget.setPointerCapture(event.pointerId); setStart(point(event)) }}
        onPointerMove={event => { if (start) setDrag(shape(start, point(event))) }} onPointerUp={finish} onPointerCancel={() => { setStart(null); setDrag(null) }}
        style={{ position: "relative", touchAction: "none", cursor: "crosshair", border: "1px solid var(--outline-v)", userSelect: "none" }}>
        {/* eslint-disable-next-line @next/next/no-img-element -- the uploaded certificate artwork served from storage */}
        <img src={imageUrl} alt={t("Your own certificate artwork (fills the whole page)")} draggable={false} style={{ display: "block", width: "100%" }} />
        {boxes.map((box, index) => (
          <div key={index} style={{ position: "absolute", ...place(box), background: box.colour || "rgba(255,255,255,0.97)", outline: "2px dashed var(--primary)" }} />
        ))}
        {drag && <div style={{ position: "absolute", ...place(drag), background: "rgba(37,99,235,0.25)", outline: "2px solid var(--primary)" }} />}
      </div>
      {boxes.map((box, index) => (
        <div key={index} style={{ display: "flex", gap: 8, alignItems: "center", marginTop: 8, fontSize: 13 }}>
          <span>{t("Box {number}", { number: index + 1 })}</span>
          <label>{t("Colour")}: <input type="color" value={box.colour || "#ffffff"} onChange={event => setColour(index, event.target.value)} aria-label={t("Colour of box {number}", { number: index + 1 })} /></label>
          {box.colour && <button type="button" className="btn btn-ghost btn-sm" onClick={() => setColour(index, "")}>{t("Copy the artwork colour")}</button>}
          <button type="button" className="btn btn-ghost btn-sm" aria-label={t("Delete")} onClick={() => setBoxes(boxes.filter((_, at) => at !== index))}><i className="ti ti-trash" /></button>
        </div>
      ))}
    </Modal>
  )
}
