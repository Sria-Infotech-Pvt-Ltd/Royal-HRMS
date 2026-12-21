"use client";

// Create or edit a rating scale: each rating's value and category name, the weighted-score range that falls in that
// category, and an optional suggested increment range (guidance for HR; never shown to employees). The server checks
// the scale (whole values 1-9, each once, ranges lowest first).

import { useState } from "react";
import Modal from "@/components/Modal";
import { useT } from "@/hooks/useI18n";
import type { RatingPoint } from "@/types/appraisal";
import type { RatingScale } from "@/types/performanceHub";

interface PointRow { value: string; label: string; min_score: string; max_score: string; increment_min: string; increment_max: string }
interface ScaleForm { code: string; name: string; is_active: boolean; points: PointRow[] }

interface Props {
  scale: RatingScale | null;
  isSaving: boolean;
  error: string;
  onClose: () => void;
  onSave: (body: object) => void;
}

const text = (value: string | number | null | undefined): string => (value === null || value === undefined ? "" : String(value));
const COLUMNS = ["min_score", "max_score", "increment_min", "increment_max"] as const;

function toForm(scale: RatingScale | null): ScaleForm {
  const points: RatingPoint[] = scale?.points.length ? scale.points : [1, 2, 3, 4, 5].map(value => ({ value, label: "" }));
  return {
    code: scale?.code ?? "", name: scale?.name ?? "", is_active: scale?.is_active ?? true,
    points: points.map(point => ({ value: text(point.value), label: point.label, min_score: text(point.min_score), max_score: text(point.max_score), increment_min: text(point.increment_min), increment_max: text(point.increment_max) })),
  };
}

function toBody(form: ScaleForm): object {
  const points = form.points.map(row => {
    const point: RatingPoint = { value: Number(row.value), label: row.label.trim() };
    for (const key of COLUMNS) if (row[key].trim()) point[key] = Number(row[key]);
    return point;
  });
  return { code: form.code.trim(), name: form.name.trim(), is_active: form.is_active, points };
}

export default function RatingScaleEditor({ scale, isSaving, error, onClose, onSave }: Props) {
  const t = useT();
  const [form, setForm] = useState<ScaleForm>(() => toForm(scale));
  const setPoint = (index: number, key: keyof PointRow, value: string) =>
    setForm(previous => ({ ...previous, points: previous.points.map((row, position) => (position === index ? { ...row, [key]: value } : row)) }));
  const headings = [t("Lowest score"), t("Highest score"), t("Suggested increment from %"), t("Suggested increment to %")];

  return (
    <Modal
      title={<h2 className="modal-title">{scale ? t("Edit rating scale") : t("New rating scale")}</h2>}
      onClose={onClose} size="lg" closeDisabled={isSaving} scrollBody
      footer={
        <>
          <button type="button" className="btn btn-ghost" onClick={onClose} disabled={isSaving}>{t("Cancel")}</button>
          <button type="button" className="btn btn-filled" onClick={() => onSave(toBody(form))} disabled={isSaving || !form.code.trim() || !form.name.trim()}>{isSaving ? t("Saving…") : t("Save")}</button>
        </>
      }
    >
      {error && <div className="alert alert-error mb-16" role="alert">{error}</div>}
      <div className="form-row cols-2">
        <div className="field-group mb-16"><label className="field-label" htmlFor="scaleCode">{t("Code")}</label>
          <input id="scaleCode" className="field-input" value={form.code} maxLength={30} onChange={event => setForm({ ...form, code: event.target.value })} /></div>
        <div className="field-group mb-16"><label className="field-label" htmlFor="scaleName">{t("Name")}</label>
          <input id="scaleName" className="field-input" value={form.name} maxLength={100} onChange={event => setForm({ ...form, name: event.target.value })} /></div>
      </div>
      <div className="table-wrap">
        <table>
          <thead><tr><th>{t("Rating")}</th><th>{t("Category")}</th>{headings.map(heading => <th key={heading}>{heading}</th>)}<th /></tr></thead>
          <tbody>
            {form.points.map((row, index) => (
              <tr key={index}>
                <td><input className="field-input perf-narrow" inputMode="numeric" aria-label={t("Rating")} value={row.value} onChange={event => setPoint(index, "value", event.target.value)} /></td>
                <td><input className="field-input" aria-label={t("Category")} value={row.label} maxLength={60} onChange={event => setPoint(index, "label", event.target.value)} /></td>
                {COLUMNS.map((key, column) => (
                  <td key={key}><input className="field-input perf-narrow" inputMode="decimal" aria-label={headings[column]} value={row[key]} onChange={event => setPoint(index, key, event.target.value)} /></td>
                ))}
                <td><button type="button" className="btn btn-ghost btn-sm" aria-label={t("Remove rating")} onClick={() => setForm({ ...form, points: form.points.filter((_, position) => position !== index) })}><i className="ti ti-trash" /></button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="appraisal-actions">
        <button type="button" className="btn btn-ghost btn-sm" onClick={() => setForm({ ...form, points: [...form.points, { value: "", label: "", min_score: "", max_score: "", increment_min: "", increment_max: "" }] })}><i className="ti ti-plus" /> {t("Add rating")}</button>
        <label className="perf-check-inline"><input type="checkbox" checked={form.is_active} onChange={event => setForm({ ...form, is_active: event.target.checked })} /> {t("Active")}</label>
      </div>
    </Modal>
  );
}
