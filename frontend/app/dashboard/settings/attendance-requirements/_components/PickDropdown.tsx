"use client";

// A compact "pick several" dropdown: a button that opens a searchable checklist, with the picked ones shown as removable chips.
// With `onSearch` the list comes from the server (a long list such as employees); without it the list is filtered here.
import { useState } from "react";
import AddMasterLink from "@/components/masterData/AddMasterLink";
import MasterDataHint, { type MasterSource } from "@/components/masterData/MasterDataHint";
import { useT } from "@/hooks/useI18n";

export interface PickEntry { id: string; name: string; hint?: string }

interface Props {
  title: string;
  entries: PickEntry[];
  /** Everything picked, by id, with the name to show (kept even when the current list no longer contains it). */
  picked: PickEntry[];
  onToggle: (entry: PickEntry) => void;
  onSearch?: (text: string) => void;
  /** Set when the choices are master records: an empty list then offers "(+) Add" instead of leaving the group out. */
  master?: MasterSource;
}

export default function PickDropdown({ title, entries, picked, onToggle, onSearch, master }: Props) {
  const t = useT();
  const [isOpen, setIsOpen] = useState(false);
  const [filter, setFilter] = useState("");
  const pickedIds = new Set(picked.map(entry => entry.id));
  const shown = onSearch ? entries : entries.filter(entry => entry.name.toLowerCase().includes(filter.trim().toLowerCase()));
  if (!onSearch && entries.length === 0) {
    if (!master) return null;
    return (
      <div style={{ marginBottom: 12 }}>
        <div style={{ fontSize: 12, fontWeight: 700, marginBottom: 4 }}>{title}</div>
        <MasterDataHint {...master} count={0} />
      </div>
    );
  }

  function search(text: string) {
    setFilter(text);
    onSearch?.(text);
  }

  return (
    <div style={{ marginBottom: 12, position: "relative" }}>
      <div style={{ fontSize: 12, fontWeight: 700, marginBottom: 4 }}>{title}</div>
      <button type="button" className="field-input" aria-expanded={isOpen} onClick={() => setIsOpen(open => !open)}
        style={{ display: "flex", justifyContent: "space-between", alignItems: "center", textAlign: "left", cursor: "pointer", width: "100%" }}>
        <span>{picked.length === 0 ? t("Everyone") : t("{count} selected", { count: picked.length })}</span>
        <i className={`ti ${isOpen ? "ti-chevron-up" : "ti-chevron-down"}`} aria-hidden="true" />
      </button>
      {isOpen && (
        <div style={{ border: "1px solid var(--outline-v)", borderRadius: 10, background: "var(--surface, #fff)", marginTop: 4, padding: 8 }}>
          <input className="field-input" type="search" value={filter} placeholder={t("Search")} aria-label={`${title}: ${t("Search")}`} onChange={event => search(event.target.value)} />
          <ul style={{ listStyle: "none", margin: "6px 0 0", padding: 0, maxHeight: 200, overflowY: "auto" }}>
            {shown.length === 0 && <li style={{ padding: 8, fontSize: 12.5, color: "var(--on-variant)" }}>{t("No matches.")} {master && <AddMasterLink kind={master.kind} />}</li>}
            {shown.map(entry => (
              <li key={entry.id}>
                <label style={{ display: "flex", alignItems: "center", gap: 8, padding: "6px 8px", cursor: "pointer", fontSize: 13 }}>
                  <input type="checkbox" checked={pickedIds.has(entry.id)} onChange={() => onToggle(entry)} />
                  <span>{entry.name}</span>
                  {entry.hint && <small style={{ color: "var(--on-variant)" }}>{entry.hint}</small>}
                </label>
              </li>
            ))}
          </ul>
        </div>
      )}
      {/* Says nothing while there are choices; it is here to reload them when one is added in another tab. */}
      {master && <MasterDataHint {...master} count={onSearch ? 1 : entries.length} />}
      {picked.length > 0 && (
        <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginTop: 6 }}>
          {picked.map(entry => (
            <span key={entry.id} className="badge badge-success" style={{ gap: 4 }}>
              {entry.name}
              <button type="button" aria-label={`${t("Remove")} ${entry.name}`} onClick={() => onToggle(entry)} style={{ background: "none", border: 0, cursor: "pointer", padding: 0, color: "inherit" }}>
                <i className="ti ti-x" aria-hidden="true" />
              </button>
            </span>
          ))}
        </div>
      )}
    </div>
  );
}
