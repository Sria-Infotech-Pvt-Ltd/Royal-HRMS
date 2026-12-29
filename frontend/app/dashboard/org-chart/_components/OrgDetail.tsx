"use client";

import type { ReactNode } from "react";
import type { JobTemplate, OrgUnit, Placement, Position } from "@/types/orgStructure";
import type { BranchOption, Selected } from "./OrgStructureClient";
import ToggleSwitch from "@/components/ToggleSwitch";
import SearchableSelect from "@/components/SearchableSelect";
import type { MasterListState, MasterSource } from "@/components/masterData/MasterDataHint";
import { confirmDialog } from "@/components/DialogProvider";
import { useT } from "@/hooks/useI18n";
import HolderAvatar from "./HolderAvatar";

interface Props {
  selected: Selected;
  units: OrgUnit[];
  positions: Position[];
  jobs: JobTemplate[];
  branches: BranchOption[];
  /** How the two lists above are doing, and where a missing one is added. */
  jobTemplateSource: MasterSource;
  branchList: MasterListState;
  canEdit: boolean;
  placementHistory: Placement[];
  placementHistoryLoading: boolean;
  onSelect: (s: Selected) => void;
  onAddSubUnit: (parentUnitId: string) => void;
  onDeleteUnit: (unitId: string) => void;
  onDeactivateUnit: (unitId: string) => void;
  onReactivateUnit: (unitId: string) => void;
  onAddPosition: (unitId: string) => void;
  onAssign: (positionId: string) => void;
  onVacate: (positionId: string) => void;
  onDeactivate: (positionId: string) => void;
  canManagePermissions: boolean;
  onPermissions: (positionId: string) => void;
  onReactivate: (positionId: string) => void;
  canDelete: boolean;
  onDelete: (positionId: string) => void;
  onCancelScheduled: (placementId: string) => void;
  onUnitField: (unitId: string, field: string, value: string | boolean | null) => void;
  onPositionField: (positionId: string, field: string, value: string | boolean | null) => void;
  onToggleChief: (position: Position) => void;
}

const STATUS_BADGE: Record<Placement["status"], { label: string; color: string; bg: string }> = {
  current:   { label: "Current",   color: "var(--success)", bg: "var(--success-c)" },
  scheduled: { label: "Scheduled", color: "var(--warn)",     bg: "var(--warn-c)" },
  ended:     { label: "Ended",     color: "var(--on-variant)", bg: "var(--bg-low)" },
};

function Avatar({ name, photoUrl, size = 30 }: { name: string; photoUrl?: string | null; size?: number }) {
  return (
    <HolderAvatar
      name={name} photoUrl={photoUrl}
      style={{
        width: size, height: size, borderRadius: "50%", flexShrink: 0,
        background: "var(--primary)", color: "#fff", fontSize: size * 0.36, fontWeight: 650,
        display: "flex", alignItems: "center", justifyContent: "center",
      }}
    />
  );
}

function SectionTitle({ children }: { children: ReactNode }) {
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 11, fontWeight: 650, letterSpacing: "0.05em", textTransform: "uppercase", color: "var(--outline)", marginTop: 20, marginBottom: 10 }}>
      {children}
      <span style={{ flex: 1, height: 1, background: "var(--outline-v)" }} />
    </div>
  );
}

function HeadBox({ icon, role, name, vacant, action }: { icon: ReactNode; role: string; name: string; vacant: boolean; action?: ReactNode }) {
  return (
    <div style={{
      border: `1px solid ${vacant ? "var(--warn)" : "var(--outline-v)"}`, borderRadius: 8, padding: "13px 14px",
      display: "flex", alignItems: "center", gap: 12,
      background: vacant ? "var(--warn-c)" : "var(--bg-low)",
    }}>
      <div style={{ width: 38, height: 38, borderRadius: 9, flexShrink: 0, display: "flex", alignItems: "center", justifyContent: "center", background: "var(--surface)", border: "1px solid var(--outline-v)", color: vacant ? "var(--warn)" : "var(--info)" }}>
        {icon}
      </div>
      <div style={{ flex: 1, minWidth: 0 }}>
        <div style={{ fontSize: 12, color: "var(--on-variant)" }}>{role}</div>
        <div style={{ fontSize: 14.5, fontWeight: 620, marginTop: 1, color: vacant ? "var(--warn)" : "var(--on-bg)", fontStyle: vacant ? "italic" : "normal" }}>{name}</div>
      </div>
      {action}
    </div>
  );
}

function PositionRow({ p, onSelect, onAssign }: { p: Position; onSelect: () => void; onAssign: () => void }) {
  const t = useT();
  return (
    <div
      onClick={onSelect}
      style={{ display: "flex", alignItems: "center", gap: 11, padding: "11px 13px", border: "1px solid var(--outline-v)", borderRadius: 8, marginBottom: 8, cursor: "pointer", opacity: p.is_active ? 1 : 0.6 }}
    >
      <div style={{ width: 30, height: 30, borderRadius: 8, background: "var(--info-c)", color: "var(--info)", display: "flex", alignItems: "center", justifyContent: "center", fontSize: 11, fontWeight: 750, flexShrink: 0 }}>S</div>
      <div style={{ flex: 1, minWidth: 0 }}>
        <div style={{ fontSize: 13.5, fontWeight: 580, display: "flex", alignItems: "center", gap: 7 }}>
          {p.title}
          {p.is_chief && <i className="ti ti-crown" style={{ color: "var(--warn)", fontSize: 13 }} />}
          {!p.is_active && <span className="badge" style={{ background: "var(--bg-low)", color: "var(--on-variant)", fontSize: 9.5, fontWeight: 650, padding: "2px 7px", borderRadius: 5 }}>{t("Inactive")}</span>}
        </div>
        <div style={{ fontSize: 11.5, color: "var(--on-variant)", marginTop: 2 }}>
          {p.job_template_name ?? "—"}{p.grade ? ` · ${p.grade}` : ""}{p.branch_name ? ` · ${p.branch_name}` : ""}
        </div>
      </div>
      {p.holder_name ? (
        <span style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 12, fontWeight: 550 }}>
          <Avatar name={p.holder_name} photoUrl={p.holder_photo_url} size={20} /> {p.holder_name}
        </span>
      ) : (
        <span style={{ fontSize: 12, color: "var(--warn)", fontStyle: "italic" }}>{t("Vacant")}</span>
      )}
      {/* A held seat changes hands only through an approved position change request. */}
      {!p.holder_name && (
        <button className="btn btn-ghost btn-sm" onClick={e => { e.stopPropagation(); onAssign(); }}>{t("Assign")}</button>
      )}
    </div>
  );
}

export default function OrgDetail({
  selected, units, positions, jobs, branches, jobTemplateSource, branchList, canEdit, placementHistory, placementHistoryLoading, onSelect,
  onAddSubUnit, onDeleteUnit, onDeactivateUnit, onReactivateUnit, onAddPosition, onAssign, onVacate, onDeactivate, canManagePermissions, onPermissions, onReactivate, canDelete, onDelete, onCancelScheduled, onUnitField, onPositionField, onToggleChief,
}: Props) {
  const t = useT();
  if (!selected) {
    return (
      <div style={{ padding: "60px 20px", textAlign: "center", color: "var(--on-variant)" }}>
        <i className="ti ti-sitemap" style={{ fontSize: 34, color: "var(--outline)", display: "block", marginBottom: 10 }} />
        {t("Select something in the structure to see its details.")}
      </div>
    );
  }

  const chiefOf = (unitId: string) => positions.find(p => p.org_unit === unitId && p.is_chief) ?? null;

  if (selected.type === "unit") {
    const unit = units.find(u => u.id === selected.id);
    if (!unit) return null;
    const poss = positions.filter(p => p.org_unit === unit.id);
    const filled = poss.filter(p => p.holder).length;
    const chief = chiefOf(unit.id);
    const parentOptions = units.filter(u => u.id !== unit.id);

    return (
      <div key={unit.id}>
        <div style={{ display: "flex", alignItems: "flex-start", gap: 13, marginBottom: 6 }}>
          <div style={{ width: 44, height: 44, borderRadius: 11, flexShrink: 0, background: "color-mix(in srgb, var(--brand) 10%, transparent)", color: "var(--primary)", display: "flex", alignItems: "center", justifyContent: "center", fontSize: 16, fontWeight: 750 }}>O</div>
          <div style={{ flex: 1 }}>
            <div style={{ fontSize: 18, fontWeight: 680 }}>{unit.name}</div>
            <div style={{ fontSize: 11, fontWeight: 650, letterSpacing: "0.04em", textTransform: "uppercase", color: "var(--on-variant)", marginTop: 3, display: "flex", alignItems: "center", gap: 8 }}>
              {t("Org unit")}
              {unit.code && <span style={{ fontFamily: "monospace", color: "var(--primary)", background: "color-mix(in srgb, var(--brand) 8%, transparent)", borderRadius: 5, padding: "1px 6px", fontSize: 11 }}>{unit.code}</span>}
              {!unit.is_active && <span className="badge" style={{ background: "var(--bg-low)", color: "var(--on-variant)", fontSize: 10.5, fontWeight: 650, padding: "2px 8px", borderRadius: 5 }}>{t("Inactive")}</span>}
            </div>
          </div>
          <div style={{ display: "flex", gap: 8, flexShrink: 0 }}>
            {canEdit && (
              <button className="btn btn-ghost btn-sm" onClick={() => onAddSubUnit(unit.id)}>
                <i className="ti ti-plus" /> {t("Sub-unit")}
              </button>
            )}
            {canEdit && (unit.is_active ? (
              <button className="btn btn-ghost btn-sm" title={t("Keeps the unit and all its history, but marks it Inactive and hides it from the org charts. Use this instead of deleting once people have held its positions.")}
                onClick={async () => {
                  if (await confirmDialog(t("Deactivate \"{name}\"? It stays in the structure with all its history, is marked Inactive and disappears from the org charts. You can reactivate it any time.", { name: unit.name }))) {
                    onDeactivateUnit(unit.id);
                  }
                }}>
                <i className="ti ti-player-pause" /> {t("Deactivate unit")}
              </button>
            ) : (
              <button className="btn btn-ghost btn-sm" onClick={() => onReactivateUnit(unit.id)}>
                <i className="ti ti-player-play" /> {t("Reactivate unit")}
              </button>
            ))}
            {canDelete && (
              <button
                className="btn btn-ghost"
                style={{ width: 32, height: 32, padding: 0, justifyContent: "center", border: "1px solid var(--outline-v)", borderRadius: 6, color: "var(--error)" }}
                onClick={async () => {
                  if (await confirmDialog(t("Permanently delete \"{name}\"? This can't be undone, and only works if none of its positions have ever been held by anyone — if any have, this will be rejected; deactivate the unit instead.", { name: unit.name }))) {
                    onDeleteUnit(unit.id);
                  }
                }}
                title={t("Delete org unit — only possible if it has no sub-units and no position in it has ever had a holder")}
               aria-label={t("Delete org unit — only possible if it has no sub-units and no position in it has ever had a holder")}>
                <i className="ti ti-trash" style={{ fontSize: 13 }} />
              </button>
            )}
          </div>
        </div>

        <SectionTitle>{t("Head of unit")}</SectionTitle>
        {!chief ? (
          <HeadBox
            icon={<i className="ti ti-user-question" />} role={t("Head of unit")} name={t("No chief position yet")} vacant
            action={canEdit && <button className="linkbtn" onClick={() => onAddPosition(unit.id)} style={{ background: "var(--primary)", color: "#fff", border: "none", borderRadius: 7, padding: "6px 10px", fontSize: 12, fontWeight: 600, cursor: "pointer" }}>{t("Add chief position")}</button>}
          />
        ) : chief.holder_name ? (
          <HeadBox
            icon={<Avatar name={chief.holder_name} photoUrl={chief.holder_photo_url} size={30} />}
            role={`${t("Head of unit")} · ${chief.title}${chief.holder_since ? ` · ${t("since {date}", { date: chief.holder_since })}` : ""}`}
            name={chief.holder_name} vacant={false}
            action={<button className="btn btn-ghost btn-sm" onClick={() => onSelect({ type: "position", id: chief.id })}>{t("Open position")}</button>}
          />
        ) : (
          <HeadBox
            icon={<i className="ti ti-user-question" />} role={`${t("Head of unit")} · ${chief.title}`} name={t("Vacant — no holder")} vacant
            action={canEdit && <button className="linkbtn" onClick={() => onAssign(chief.id)} style={{ background: "var(--primary)", color: "#fff", border: "none", borderRadius: 7, padding: "6px 10px", fontSize: 12, fontWeight: 600, cursor: "pointer" }}>{t("Assign holder")}</button>}
          />
        )}

        <SectionTitle>{t("Details")}</SectionTitle>
        <div className="form-row cols-2">
          <div className="field-group">
            <label className="field-label">{t("Unit name")}</label>
            <input className="field-input" defaultValue={unit.name} disabled={!canEdit} onBlur={e => e.target.value !== unit.name && onUnitField(unit.id, "name", e.target.value)} />
          </div>
          <div className="field-group">
            <label className="field-label">{t("Code")}</label>
            <input className="field-input" style={{ fontFamily: "monospace" }} defaultValue={unit.code} disabled={!canEdit} onBlur={e => onUnitField(unit.id, "code", e.target.value.toUpperCase())} />
          </div>
          <div className="field-group">
            <label className="field-label">{t("Parent unit")}</label>
            <SearchableSelect
              value={unit.parent ?? ""} disabled={!canEdit}
              onChange={v => onUnitField(unit.id, "parent", v || null)}
              placeholder={t("None — top level")}
              options={parentOptions.map(o => ({ value: o.id, label: o.name }))}
              inputClassName="field-input"
            />
          </div>
          <div className="field-group">
            <label className="field-label">{t("Cost center")} <span style={{ fontWeight: 400, color: "var(--on-variant)" }}>{t("(optional)")}</span></label>
            <input className="field-input" style={{ fontFamily: "monospace" }} defaultValue={unit.cost_center} disabled={!canEdit} placeholder="CC-…" onBlur={e => onUnitField(unit.id, "cost_center", e.target.value.toUpperCase())} />
          </div>
        </div>
        <div style={{ marginTop: 4 }}>
          <ToggleSwitch
            checked={unit.is_department_level}
            disabled={!canEdit}
            onChange={checked => onUnitField(unit.id, "is_department_level", checked)}
            label={<>{t("This unit counts as a")} <b>{t("department")}</b> {t("for leave eligibility and reporting.")}</>}
          />
        </div>

        <SectionTitle>
          {t("Positions in this unit")}
          {canEdit && <button className="linkbtn" onClick={() => onAddPosition(unit.id)} style={{ background: "var(--primary-c, color-mix(in srgb, var(--brand) 10%, transparent))", color: "var(--primary)", border: "1px solid color-mix(in srgb, var(--brand) 20%, transparent)", borderRadius: 7, padding: "5px 10px", fontSize: 11.5, fontWeight: 600, cursor: "pointer", whiteSpace: "nowrap" }}><i className="ti ti-plus" style={{ fontSize: 11 }} /> {t("Add position")}</button>}
        </SectionTitle>
        {poss.length === 0 && <div style={{ fontSize: 12.5, color: "var(--on-variant)", padding: "6px 0" }}>{t("No positions yet in this unit.")}</div>}
        {poss.map(p => <PositionRow key={p.id} p={p} onSelect={() => onSelect({ type: "position", id: p.id })} onAssign={() => onAssign(p.id)} />)}
        <div style={{ display: "flex", gap: 20, marginTop: 12, paddingTop: 12, borderTop: "1px solid var(--outline-v)" }}>
          <div style={{ fontSize: 12, color: "var(--on-variant)" }}><b style={{ fontSize: 16, fontWeight: 700, color: "var(--on-bg)", display: "block" }}>{poss.length}</b>{t("positions")}</div>
          <div style={{ fontSize: 12, color: "var(--on-variant)" }}><b style={{ fontSize: 16, fontWeight: 700, color: "var(--on-bg)", display: "block" }}>{filled}</b>{t("filled")}</div>
          <div style={{ fontSize: 12, color: "var(--on-variant)" }}><b style={{ fontSize: 16, fontWeight: 700, color: "var(--on-bg)", display: "block" }}>{poss.length - filled}</b>{t("vacant")}</div>
        </div>
      </div>
    );
  }

  if (selected.type === "position") {
    const p = positions.find(x => x.id === selected.id);
    if (!p) return null;
    // Changing these on a taken seat would change somebody's position without an approved request; the server refuses it too.
    const isFilled = Boolean(p.holder || p.scheduled);

    return (
      <div key={p.id}>
        <div style={{ display: "flex", alignItems: "flex-start", gap: 13, marginBottom: 6 }}>
          <div style={{ width: 44, height: 44, borderRadius: 11, flexShrink: 0, background: "var(--info-c)", color: "var(--info)", display: "flex", alignItems: "center", justifyContent: "center", fontSize: 16, fontWeight: 750, opacity: p.is_active ? 1 : 0.6 }}>S</div>
          <div style={{ flex: 1 }}>
            <div style={{ fontSize: 18, fontWeight: 680, display: "flex", alignItems: "center", gap: 8 }}>
              {p.title} {p.is_chief && <i className="ti ti-crown" style={{ color: "var(--warn)", fontSize: 16 }} />}
              {!p.is_active && <span className="badge" style={{ background: "var(--bg-low)", color: "var(--on-variant)", fontSize: 10.5, fontWeight: 650, padding: "2px 8px", borderRadius: 5 }}>{t("Inactive")}</span>}
            </div>
            <div style={{ fontSize: 11, fontWeight: 650, letterSpacing: "0.04em", textTransform: "uppercase", color: "var(--on-variant)", marginTop: 3 }}>
              {t("Position")} · {p.org_unit_name}{p.branch_name ? ` · ${p.branch_name}` : ""}
            </div>
          </div>
          <div style={{ display: "flex", gap: 8, flexShrink: 0 }}>
            {canManagePermissions && (
              <button className="btn btn-ghost btn-sm" onClick={() => onPermissions(p.id)}>
                <i className="ti ti-shield-lock" /> {t("Permissions")}
              </button>
            )}
            {canEdit && (
              p.is_active ? (
                <button className="btn btn-ghost btn-sm" disabled={isFilled} title={isFilled ? t("This position is filled: its title, org unit and job template are locked, and it cannot be deactivated.") : undefined} onClick={() => onDeactivate(p.id)}>
                  <i className="ti ti-eye-off" /> {t("Deactivate")}
                </button>
              ) : (
                <button className="btn btn-ghost btn-sm" onClick={() => onReactivate(p.id)}>
                  <i className="ti ti-eye" /> {t("Reactivate")}
                </button>
              )
            )}
            {canDelete && (
              <button
                className="btn btn-ghost"
                style={{ width: 32, height: 32, padding: 0, justifyContent: "center", border: "1px solid var(--outline-v)", borderRadius: 6, color: "var(--error)" }}
                onClick={async () => {
                  if (await confirmDialog(t("Permanently delete \"{name}\"? This can't be undone, and only works if it has never had a holder — if it has any placement history, this will be rejected; deactivate it instead.", { name: p.title }))) {
                    onDelete(p.id);
                  }
                }}
                title={t("Delete position — only possible if it has no placement history")}
               aria-label={t("Delete position — only possible if it has no placement history")}>
                <i className="ti ti-trash" style={{ fontSize: 13 }} />
              </button>
            )}
          </div>
        </div>

        <SectionTitle>{t("Holder")}</SectionTitle>
        {p.holder_name ? (
          <HeadBox
            icon={<Avatar name={p.holder_name} photoUrl={p.holder_photo_url} size={30} />}
            role={p.holder_since ? t("Current holder · since {date}", { date: p.holder_since }) : t("Current holder")}
            name={p.holder_name} vacant={false}
            action={canEdit && (
              <button className="btn btn-ghost btn-sm" onClick={() => onVacate(p.id)}>{t("Vacate")}</button>
            )}
          />
        ) : (
          <HeadBox
            icon={<i className="ti ti-user-question" />} role={t("Current holder")} name={t("Vacant")} vacant
            action={canEdit && <button className="linkbtn" onClick={() => onAssign(p.id)} style={{ background: "var(--primary)", color: "#fff", border: "none", borderRadius: 7, padding: "6px 10px", fontSize: 12, fontWeight: 600, cursor: "pointer" }}>{t("Assign holder")}</button>}
          />
        )}

        {p.scheduled && (() => {
          const scheduled = p.scheduled;
          return (
            <div style={{
              marginTop: 10, display: "flex", alignItems: "center", gap: 10, padding: "10px 14px",
              background: "var(--warn-c)", border: "1px solid var(--warn)", borderRadius: 8, fontSize: 12.5,
            }}>
              <i className="ti ti-clock" style={{ color: "var(--warn)", fontSize: 15 }} />
              <div style={{ flex: 1 }}>
                <b>{scheduled.employee_name}</b> {t("is scheduled to take this seat on")} <b>{scheduled.effective_from}</b>.
              </div>
              {canEdit && (
                <button className="btn btn-ghost btn-sm" onClick={() => onCancelScheduled(scheduled.placement_id)}>{t("Cancel")}</button>
              )}
            </div>
          );
        })()}

        <SectionTitle>{t("Reporting")}</SectionTitle>
        <div className="field-group">
          <label className="field-label">{t("Reports to")}</label>
          <input className="field-input" disabled value={p.reports_to ? `${p.reports_to.holder_name ?? t("Vacant")} · ${p.reports_to.title}` : "—"} style={{ background: "var(--bg-low)", color: "var(--on-variant)" }} />
        </div>

        <SectionTitle>{t("Details")}</SectionTitle>
        {canEdit && isFilled && (
          <div style={{ marginBottom: 12, fontSize: 12, color: "var(--on-variant)" }}>
            <i className="ti ti-lock" style={{ marginRight: 6 }} aria-hidden="true" />
            {t("This position is filled: its title, org unit and job template are locked, and it cannot be deactivated.")}{" "}
            {t("A new position or department goes through Change position on the employee's record, with HR approval.")}
          </div>
        )}
        <div className="form-row cols-2">
          <div className="field-group">
            <label className="field-label">{t("Position title")}</label>
            <input className="field-input" defaultValue={p.title} disabled={!canEdit || isFilled} onBlur={e => e.target.value !== p.title && onPositionField(p.id, "title", e.target.value)} />
          </div>
          <div className="field-group">
            <label className="field-label">{t("Grade / band")}</label>
            <input className="field-input" style={{ fontFamily: "monospace" }} defaultValue={p.grade} disabled={!canEdit} onBlur={e => onPositionField(p.id, "grade", e.target.value.toUpperCase())} />
          </div>
          <div className="field-group">
            <label className="field-label">{t("Org unit")}</label>
            <SearchableSelect
              value={p.org_unit} disabled={!canEdit || isFilled}
              onChange={v => onPositionField(p.id, "org_unit", v)}
              options={units.map(u => ({ value: u.id, label: u.name }))}
              inputClassName="field-input"
            />
          </div>
          <div className="field-group">
            <label className="field-label">{t("Job template")}</label>
            <SearchableSelect
              value={p.job_template ?? ""} disabled={!canEdit || isFilled}
              onChange={v => onPositionField(p.id, "job_template", v || null)}
              placeholder={t("None")}
              options={jobs.map(j => ({ value: j.id, label: `${j.name}${j.band ? ` · ${j.band}` : ""}` }))}
              inputClassName="field-input" master={canEdit && !isFilled ? jobTemplateSource : undefined}
            />
          </div>
          <div className="field-group">
            <label className="field-label">{t("Company Code")} <span style={{ fontWeight: 400, color: "var(--on-variant)" }}>{t("(optional — leave unset for a company-wide seat)")}</span></label>
            <SearchableSelect
              value={p.branch != null ? String(p.branch) : ""} disabled={!canEdit}
              onChange={v => onPositionField(p.id, "branch", v || null)}
              placeholder={t("Company-wide")}
              options={branches.map(b => ({ value: String(b.id), label: b.branch_name }))}
              inputClassName="field-input" master={canEdit ? { kind: "branch", list: branchList } : undefined}
            />
          </div>
        </div>
        <div style={{ marginTop: 4 }}>
          <ToggleSwitch
            checked={p.is_chief}
            disabled={!canEdit}
            onChange={() => onToggleChief(p)}
            label={<>{t("This position is the")} <b>{t("head")}</b> {t("of {unit}.", { unit: p.org_unit_name })}</>}
          />
        </div>

        <SectionTitle>{t("Placement history")}</SectionTitle>
        {placementHistoryLoading && <div style={{ fontSize: 12.5, color: "var(--on-variant)", padding: "6px 0" }}>{t("Loading…")}</div>}
        {!placementHistoryLoading && placementHistory.length === 0 && (
          <div style={{ fontSize: 12.5, color: "var(--on-variant)", padding: "6px 0" }}>{t("No placements yet on this seat.")}</div>
        )}
        {!placementHistoryLoading && placementHistory.map(pl => {
          const badge = STATUS_BADGE[pl.status];
          return (
            <div key={pl.id} style={{ display: "flex", alignItems: "center", gap: 11, padding: "9px 12px", border: "1px solid var(--outline-v)", borderRadius: 8, marginBottom: 7 }}>
              <Avatar name={pl.employee_name} size={26} />
              <div style={{ flex: 1, minWidth: 0 }}>
                <div style={{ fontSize: 13, fontWeight: 570 }}>{pl.employee_name}</div>
                <div style={{ fontSize: 11.5, color: "var(--on-variant)", marginTop: 1 }}>
                  {pl.effective_from} – {pl.effective_to ?? t("present")}{pl.note ? ` · ${pl.note}` : ""}
                </div>
              </div>
              <span className="badge" style={{ background: badge.bg, color: badge.color, fontSize: 10.5, fontWeight: 650, padding: "3px 9px", borderRadius: 5, flexShrink: 0 }}>
                {t(badge.label)}
              </span>
            </div>
          );
        })}
      </div>
    );
  }

  // person
  const held = positions.filter(p => p.holder === selected.id);
  const name = held[0]?.holder_name ?? t("Employee");
  const rep = held[0]?.reports_to;

  return (
    <div key={selected.id}>
      <div style={{ display: "flex", alignItems: "flex-start", gap: 13, marginBottom: 6 }}>
        <Avatar name={name} size={44} />
        <div>
          <div style={{ fontSize: 18, fontWeight: 680 }}>{name}</div>
          <div style={{ fontSize: 11, fontWeight: 650, letterSpacing: "0.04em", textTransform: "uppercase", color: "var(--on-variant)", marginTop: 3 }}>{t("Employee")}</div>
        </div>
      </div>

      <SectionTitle>{t("Holds")}</SectionTitle>
      {held.length === 0 && <div style={{ fontSize: 12.5, color: "var(--on-variant)" }}>{t("Not placed on any position.")}</div>}
      {held.map(p => <PositionRow key={p.id} p={p} onSelect={() => onSelect({ type: "position", id: p.id })} onAssign={() => onAssign(p.id)} />)}

      <SectionTitle>{t("Reporting")}</SectionTitle>
      <div className="field-group">
        <label className="field-label">{t("Reports to")}</label>
        <input className="field-input" disabled value={rep ? `${rep.holder_name ?? t("Vacant")} · ${rep.title}` : "—"} style={{ background: "var(--bg-low)", color: "var(--on-variant)" }} />
      </div>
    </div>
  );
}
