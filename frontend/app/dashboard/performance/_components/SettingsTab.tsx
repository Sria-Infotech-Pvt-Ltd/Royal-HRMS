"use client";

// HR's appraisal settings: rating scales and appraisal templates. Nothing here is a built-in percentage or category:
// every rating, score range, weightage and suggested increment range comes from what HR saves.

import { useState } from "react";
import { useAppraisalSetup } from "@/hooks/useAppraisalSetup";
import MasterDataHint from "@/components/masterData/MasterDataHint";
import { useT } from "@/hooks/useI18n";
import type { RatingScale, ReviewTemplate } from "@/types/performanceHub";
import RatingScaleEditor from "./RatingScaleEditor";
import TemplateEditor from "./TemplateEditor";

type Editing = { kind: "scale"; item: RatingScale | null } | { kind: "template"; item: ReviewTemplate | null } | null;

export default function SettingsTab() {
  const t = useT();
  const setup = useAppraisalSetup(true);
  const [editing, setEditing] = useState<Editing>(null);
  const open = (next: Editing) => { setup.clearError(); setEditing(next); };
  const save = async (body: object) => {
    if (!editing) return;
    if (await setup.save(editing.kind, editing.item?.id ?? null, body)) setEditing(null);
  };

  return (
    <div className="perf-grid">
      {setup.loadError && <div className="alert alert-error">{setup.loadError}</div>}
      <section className="card perf-card">
        <header>
          <h3><i className="ti ti-stars" /> {t("Rating scales")}</h3>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => open({ kind: "scale", item: null })}><i className="ti ti-plus" /> {t("New scale")}</button>
        </header>
        {setup.isLoading && setup.scales.length === 0 ? <p className="perf-muted">{t("Loading…")}</p> : (
          <ul className="perf-attention">
            {setup.scales.map(scale => (
              <li key={scale.id}>
                <span className="perf-attention-text">
                  <strong>{scale.name}</strong>
                  <span>{scale.points.map(point => `${point.value} · ${t(point.label)}`).join(", ")}</span>
                </span>
                {!scale.is_active && <span className="badge badge-neutral">{t("Inactive")}</span>}
                <button type="button" className="btn btn-ghost btn-sm" onClick={() => open({ kind: "scale", item: scale })}>{t("Edit")}</button>
              </li>
            ))}
          </ul>
        )}
      </section>
      <section className="card perf-card">
        <header>
          <h3><i className="ti ti-template" /> {t("Appraisal templates")}</h3>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => open({ kind: "template", item: null })} disabled={setup.scales.length === 0}><i className="ti ti-plus" /> {t("New template")}</button>
        </header>
        {/* A template needs a rating scale; it is added on this same page. */}
        <MasterDataHint kind="ratingScale" count={setup.scales.length} list={setup.scaleList} onAdd={() => open({ kind: "scale", item: null })} />
        {setup.isLoading && setup.templates.length === 0 ? <p className="perf-muted">{t("Loading…")}</p> : (
          <ul className="perf-attention">
            {setup.templates.map(template => (
              <li key={template.id}>
                <span className="perf-attention-text">
                  <strong>{template.name}</strong>
                  <span>
                    {template.sections.filter(section => section.weight > 0).map(section => `${t(section.label)} ${section.weight}%`).join(" · ")}
                    {` · ${template.rating_scale_name}`}
                    {[...template.departments, ...template.designations, ...template.employee_types].length > 0 ? ` · ${[...template.departments, ...template.designations, ...template.employee_types].join(", ")}` : ` · ${t("Everyone")}`}
                  </span>
                </span>
                {!template.is_active && <span className="badge badge-neutral">{t("Inactive")}</span>}
                <button type="button" className="btn btn-ghost btn-sm" onClick={() => open({ kind: "template", item: template })}>{t("Edit")}</button>
              </li>
            ))}
          </ul>
        )}
      </section>
      {editing?.kind === "scale" && <RatingScaleEditor scale={editing.item} isSaving={setup.isSaving} error={setup.error} onClose={() => setEditing(null)} onSave={save} />}
      {editing?.kind === "template" && <TemplateEditor template={editing.item} scales={setup.scales} isSaving={setup.isSaving} error={setup.error} onClose={() => setEditing(null)} onSave={save} />}
    </div>
  );
}
