"use client";

import { useEffect, useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";

export interface PersonOption { id: string; name: string; employee_id: string; branch: string }

const labelOf = (p: Pick<PersonOption, "name" | "employee_id" | "branch">) =>
  `${p.name}${p.employee_id ? ` (${p.employee_id})` : ""}${p.branch ? ` · ${p.branch}` : ""}`;

/**
 * Type-to-search employee picker for the payroll approval screens. Searches the
 * server (name or employee ID), so every active employee can be found — not
 * only the first page of the employee directory. `purpose` decides which
 * permission the server checks (rules / access / reassign).
 */
export default function PersonPicker({ purpose, cycleId, value, selectedLabel, onChange, label, placeholder }: {
  purpose: "rules" | "access" | "reassign";
  cycleId?: string;
  value: string;
  /** Label of the current value (e.g. an existing rule's approver), shown until changed. */
  selectedLabel?: string;
  onChange: (id: string, label: string) => void;
  label: string;
  placeholder?: string;
}) {
  const [text, setText] = useState("");
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [picked, setPicked] = useState(selectedLabel ?? "");

  useEffect(() => {
    const t = setTimeout(() => setQuery(text.trim()), 300);
    return () => clearTimeout(t);
  }, [text]);

  const params = new URLSearchParams({ purpose, q: query });
  if (cycleId) params.set("cycle", cycleId);
  const { data, loading, error } = useFetch<PersonOption[]>(
    open && query ? `${API.payroll.peopleSearch}?${params.toString()}` : null);
  const results = data ?? [];

  return (
    <div className="field-group mb-16" style={{ position: "relative" }}>
      <label className="field-label">{label}</label>
      {value && picked && !open ? (
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <div className="field-input" style={{ flex: 1, background: "var(--bg-low)" }}>{picked}</div>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => { setOpen(true); setText(""); }}>
            <i className="ti ti-pencil" /> Change
          </button>
        </div>
      ) : (
        <input className="field-input" value={text} autoFocus={open}
          placeholder={placeholder ?? "Type a name or employee ID…"}
          onFocus={() => setOpen(true)}
          onChange={e => { setText(e.target.value); setOpen(true); }} />
      )}
      {open && query && (
        <div style={{ position: "absolute", zIndex: 30, left: 0, right: 0, marginTop: 4, background: "var(--bg)",
                      border: "1px solid var(--outline-v)", borderRadius: "var(--radius)", maxHeight: 240, overflowY: "auto",
                      boxShadow: "0 4px 16px rgba(0,0,0,0.12)" }}>
          {loading && <div style={{ padding: 10, fontSize: 13, color: "var(--on-variant)" }}>Searching…</div>}
          {error && <div style={{ padding: 10, fontSize: 13, color: "var(--error)" }}>{error}</div>}
          {!loading && !error && results.length === 0 && (
            <div style={{ padding: 10, fontSize: 13, color: "var(--on-variant)" }}>No matching employees.</div>
          )}
          {results.map(p => (
            <button key={p.id} type="button"
              onClick={() => { const l = labelOf(p); setPicked(l); onChange(p.id, l); setOpen(false); setText(""); }}
              style={{ display: "block", width: "100%", textAlign: "left", padding: "8px 12px", border: 0,
                       background: p.id === value ? "rgba(30,78,140,0.08)" : "transparent", cursor: "pointer", fontSize: 13 }}>
              {labelOf(p)}
            </button>
          ))}
        </div>
      )}
      {open && value && picked && (
        <button type="button" className="btn btn-ghost btn-sm" style={{ marginTop: 6 }} onClick={() => setOpen(false)}>
          Keep {picked}
        </button>
      )}
    </div>
  );
}

export { labelOf as personLabel };
