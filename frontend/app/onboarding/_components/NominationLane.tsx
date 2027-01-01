"use client";

// One nomination scheme (EPF + EPS, Gratuity, Both): a bar showing how much of the 100% is assigned, one row per nominee picked from
// the family list, and quick actions (add, split equally, fill the rest). The line on the right says what is still to give, or how
// far over it is, while the shares are typed; a scheme with nominees can only be saved at exactly 100%.

import { useT } from "@/hooks/useI18n";
import { tr } from "@/lib/i18n/tr";
import { RELATIONSHIP_LABELS, type FamilyEntry, type NomineeEntry } from "./familyNominationTypes";
import { equalShares, isMinor, remainingFor, schemeState, type SchemeState } from "./nominationRules";

interface Props {
  scheme: { value: string; label: string; hint: string };
  /** The nominees of THIS scheme only. */
  nominees: NomineeEntry[];
  /** Every nominee, so "fill the rest" can see what the other nominees of the scheme already hold. */
  allNominees: NomineeEntry[];
  total: number;
  members: FamilyEntry[];
  canAdd: boolean;
  onAdd: () => void;
  /** Called instead of onAdd when there is nobody to nominate yet, so the button can explain and help rather than sit dead. */
  onBlocked?: () => void;
  onField: (id: string, field: keyof NomineeEntry, value: string) => void;
  onRemove: (id: string) => void;
}

const BAR_COLOUR: Record<SchemeState, string> = {
  empty: "var(--line, #e5e7eb)", short: "var(--warn, #d97706)", complete: "var(--success, #16a34a)", over: "var(--crit, #dc2626)",
};

function statusText(state: SchemeState, total: number): string {
  if (state === "empty") return tr("No nominee yet");
  if (state === "complete") return tr("Complete: 100%");
  if (state === "over") return tr("Over by {excess}%: lower a share", { excess: total - 100 });
  return tr("{remaining}% still to assign", { remaining: 100 - total });
}

function memberLabel(member: FamilyEntry): string {
  const name = member.name.trim() || tr("Unnamed member");
  return member.relationship ? `${name} (${tr(RELATIONSHIP_LABELS[member.relationship] ?? member.relationship)})` : name;
}

export default function NominationLane({ scheme, nominees, allNominees, total, members, canAdd, onAdd, onBlocked, onField, onRemove }: Props) {
  const t = useT();
  const state = schemeState(total, nominees.length);
  const shares = equalShares(nominees.length);
  return (
    <section aria-label={t("{scheme} nomination", { scheme: t(scheme.label) })} style={{ border: "1px solid var(--line, #e5e7eb)", borderRadius: 12, background: "var(--surface, #fff)", padding: "12px 14px" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", gap: 8, flexWrap: "wrap" }}>
        <div><b style={{ fontSize: 14 }}>{t(scheme.label)}</b> <span style={{ fontSize: 12, color: "var(--muted)" }}>{t(scheme.hint)}</span></div>
        <span role="status" style={{ fontSize: 12, fontWeight: 600, color: state === "empty" ? "var(--muted)" : BAR_COLOUR[state] }}>{statusText(state, total)}</span>
      </div>
      <div role="progressbar" aria-label={t("{scheme} shares assigned", { scheme: t(scheme.label) })} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.min(total, 100)}
        style={{ height: 8, borderRadius: 999, background: "var(--surface-2, #f3f4f6)", margin: "10px 0 12px", overflow: "hidden" }}>
        <div style={{ width: `${Math.min(total, 100)}%`, height: "100%", background: BAR_COLOUR[state], transition: "width .2s" }} />
      </div>

      {nominees.map(nominee => {
        const picked = members.find(member => member.id === nominee.family_member);
        const rest = remainingFor(allNominees, scheme.value, nominee.id);
        return (
          <div key={nominee.id} style={{ marginBottom: 10 }}>
            <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
              <select aria-label={t("{scheme} nominee", { scheme: t(scheme.label) })} className="field-input field-select" style={{ flex: "1 1 220px" }} value={nominee.family_member}
                onChange={event => onField(nominee.id, "family_member", event.target.value)}>
                <option value="">{t("— Select from family —")}</option>
                {members.map(member => (
                  <option key={member.id} value={member.id} disabled={nominees.some(other => other.id !== nominee.id && other.family_member === member.id)}>{memberLabel(member)}</option>
                ))}
              </select>
              <input aria-label={t("{scheme} share for {name}", { scheme: t(scheme.label), name: picked?.name.trim() || t("this nominee") })} className="field-input" type="number" min={0} max={100} style={{ width: 84 }}
                value={nominee.share_percentage} onChange={event => onField(nominee.id, "share_percentage", event.target.value.replace(/[^0-9]/g, ""))} />
              <span aria-hidden="true" style={{ fontSize: 13, color: "var(--muted)" }}>%</span>
              {rest > 0 && Number(nominee.share_percentage) !== rest && (
                <button type="button" className="rvbtn" onClick={() => onField(nominee.id, "share_percentage", String(rest))}>{t("Fill the rest ({rest}%)", { rest })}</button>
              )}
              <button type="button" className="rvbtn ghost" aria-label={t("Remove {scheme} nominee {name}", { scheme: t(scheme.label), name: picked?.name.trim() || "" }).trim()} onClick={() => onRemove(nominee.id)}
                style={{ color: "var(--crit, #dc2626)" }} title={t("Remove")}>
                <i className="ti ti-trash" aria-hidden="true" />
              </button>
            </div>
            {picked && isMinor(picked.date_of_birth) && (
              <div role="note" style={{ fontSize: 11.5, color: "var(--warn, #b45309)", marginTop: 4 }}>
                {t("{name} is under 18. Check whether a guardian must be named for a minor nominee.", { name: picked.name.trim() || t("This person") })}
              </div>
            )}
          </div>
        );
      })}

      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        <button type="button" className={`rvbtn pri${canAdd ? "" : " is-blocked"}`} aria-disabled={!canAdd} title={canAdd ? undefined : t("Needs a family member with a name first")} onClick={canAdd ? onAdd : onBlocked}>
          <i className="ti ti-plus" aria-hidden="true" /> {t("Add nominee")}
        </button>
        {nominees.length > 1 && (
          <button type="button" className="rvbtn ghost" onClick={() => nominees.forEach((nominee, index) => onField(nominee.id, "share_percentage", String(shares[index])))}>
            {t("Split equally")}
          </button>
        )}
      </div>
    </section>
  );
}
