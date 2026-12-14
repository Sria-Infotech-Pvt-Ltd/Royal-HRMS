"use client";

import { useEffect, useState, type CSSProperties } from "react";
import clientApi from "@/lib/clientApi";
import Modal from "@/components/Modal";
import {
  EMAIL_TEMPLATE_CATEGORIES, CATEGORY_NAME_MAX, categoryDetail, categoriesFrom, categoryCode,
  categoryError, categoryLabel, categoryLock, findCategory,
  type ApiTemplateCategory,
} from "../_data";

interface Props {
  onClose:   () => void;
  /** Called after any add / rename / delete so the Templates page refreshes its list. */
  onChanged: () => void;
  notify:    (msg: string, ok?: boolean) => void;
}

const clean = (s: string) => s.trim().replace(/\s+/g, " ");

/**
 * Add, rename (display name only — the code never changes) and delete email
 * template categories. Built-in categories and categories still used by
 * templates are protected here and again by the API.
 */
export default function ManageCategoriesModal({ onClose, onChanged, notify }: Props) {
  const [categories, setCategories] = useState<ApiTemplateCategory[]>([]);
  const [loading,    setLoading]    = useState(true);
  const [loadError,  setLoadError]  = useState("");
  const [busy,       setBusy]       = useState(false);

  const [newName,  setNewName]  = useState("");
  const [addError, setAddError] = useState("");

  const [editId,    setEditId]    = useState<number | null>(null);
  const [editName,  setEditName]  = useState("");
  const [editError, setEditError] = useState("");

  const [deleting, setDeleting] = useState<ApiTemplateCategory | null>(null);

  async function load() {
    setLoadError("");
    try {
      const res = await clientApi.get(EMAIL_TEMPLATE_CATEGORIES);
      setCategories(categoriesFrom(res.data));
    } catch (e) {
      setLoadError(categoryError(e, "Couldn't load the categories."));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => { void load(); }, []);

  async function afterChange(msg: string) {
    notify(msg, true);
    onChanged();
    await load();
  }

  async function handleAdd() {
    const displayName = clean(newName);
    setAddError("");
    if (!displayName) { setAddError("Enter a category name."); return; }
    const existing = findCategory(categories, displayName);
    if (existing) { setAddError(`A category named “${categoryLabel(existing)}” already exists.`); return; }
    const code = categoryCode(displayName);
    if (!code) { setAddError("The name needs at least one English letter (A–Z)."); return; }
    setBusy(true);
    try {
      await clientApi.post(EMAIL_TEMPLATE_CATEGORIES, { name: code, display_name: displayName });
      setNewName("");
      await afterChange(`Category “${displayName}” added successfully.`);
    } catch (e) {
      setAddError(categoryError(e, "Couldn't add the category. Please try again."));
    } finally {
      setBusy(false);
    }
  }

  function startEdit(cat: ApiTemplateCategory) {
    setEditId(cat.id); setEditName(categoryLabel(cat)); setEditError("");
  }

  async function handleRename(cat: ApiTemplateCategory) {
    const displayName = clean(editName);
    setEditError("");
    if (!displayName) { setEditError("Enter a category name."); return; }
    if (displayName === categoryLabel(cat)) { setEditId(null); return; }
    const clash = categories.find(c => c.id !== cat.id && categoryLabel(c).toLowerCase() === displayName.toLowerCase());
    if (clash) { setEditError(`A category named “${categoryLabel(clash)}” already exists.`); return; }
    setBusy(true);
    try {
      await clientApi.patch(categoryDetail(cat.id), { display_name: displayName });
      setEditId(null);
      await afterChange(`Category renamed to “${displayName}”.`);
    } catch (e) {
      setEditError(categoryError(e, "Couldn't rename the category. Please try again."));
    } finally {
      setBusy(false);
    }
  }

  async function handleDelete() {
    if (!deleting) return;
    const cat = deleting;
    setBusy(true);
    try {
      await clientApi.delete(categoryDetail(cat.id));
      setDeleting(null);
      await afterChange(`Category “${categoryLabel(cat)}” deleted successfully.`);
    } catch (e) {
      setDeleting(null);
      notify(categoryError(e, "Couldn't delete the category. Please try again."), false);
      await load();
    } finally {
      setBusy(false);
    }
  }

  const iconBtn: CSSProperties = {
    background: "none", border: "none", padding: 4, cursor: "pointer", color: "var(--on-variant)", lineHeight: 1,
  };

  return (
    <>
      <Modal
        title="Manage Template Categories"
        onClose={onClose}
        closeDisabled={busy}
        size="lg"
        maxWidth={640}
        scrollBody
        footer={<button className="btn btn-ghost" onClick={onClose} disabled={busy} suppressHydrationWarning>Close</button>}
      >
        {/* Add */}
        <div className="field-group" style={{ marginBottom: 16 }}>
          <label className="field-label">Add a category</label>
          <div style={{ display: "flex", gap: 8 }}>
            <input className="field-input" placeholder="e.g. Birthday Wishes" autoComplete="off" suppressHydrationWarning
              maxLength={CATEGORY_NAME_MAX} value={newName} style={{ flex: 1 }}
              onChange={e => { setNewName(e.target.value); setAddError(""); }}
              onKeyDown={e => { if (e.key === "Enter") { e.preventDefault(); if (!busy) void handleAdd(); } }} />
            <button className="btn btn-filled btn-sm" onClick={() => void handleAdd()} disabled={busy || !newName.trim()} suppressHydrationWarning>
              <i className="ti ti-plus" /> Add Category
            </button>
          </div>
          {newName.trim() && categoryCode(newName) && !addError && (
            <span style={{ fontSize: 11, color: "var(--outline)", marginTop: 2 }}>
              Code: <code>{categoryCode(newName)}</code> (permanent — only the name can be changed later)
            </span>
          )}
          {addError && <span className="field-error" role="alert">{addError}</span>}
        </div>

        {/* List */}
        {loading ? (
          <div style={{ fontSize: 12, color: "var(--on-variant)", padding: "8px 0" }}>
            <i className="ti ti-loader-2" style={{ animation: "spin 1s linear infinite" }} /> Loading categories…
          </div>
        ) : loadError ? (
          <div className="field-error" role="alert">{loadError}</div>
        ) : categories.length === 0 ? (
          <div style={{ fontSize: 12, color: "var(--on-variant)", padding: "8px 0" }}>No categories yet.</div>
        ) : (
          <div style={{ border: "1px solid var(--outline-v)", borderRadius: "var(--radius)", overflow: "hidden" }}>
            {categories.map((cat, i) => {
              const renameLock = categoryLock(cat, "rename");
              const deleteLock = categoryLock(cat, "delete");
              const count      = cat.template_count ?? 0;
              const editing    = editId === cat.id;
              return (
                <div key={cat.id} style={{ padding: "10px 14px", borderTop: i ? "1px solid var(--outline-v)" : "none" }}>
                  {editing ? (
                    <>
                      <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
                        <input className="field-input" autoFocus autoComplete="off" suppressHydrationWarning
                          maxLength={CATEGORY_NAME_MAX} value={editName} style={{ flex: 1 }}
                          onChange={e => { setEditName(e.target.value); setEditError(""); }}
                          onKeyDown={e => {
                            if (e.key === "Enter") { e.preventDefault(); if (!busy) void handleRename(cat); }
                            else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); setEditId(null); }
                          }} />
                        <button className="btn btn-filled btn-sm" disabled={busy || !editName.trim()} onClick={() => void handleRename(cat)} suppressHydrationWarning>Save</button>
                        <button className="btn btn-ghost btn-sm" disabled={busy} onClick={() => setEditId(null)} suppressHydrationWarning>Cancel</button>
                      </div>
                      <span style={{ fontSize: 11, color: "var(--outline)" }}>Code <code>{cat.name}</code> stays the same.</span>
                      {editError && <span className="field-error" role="alert" style={{ display: "block" }}>{editError}</span>}
                    </>
                  ) : (
                    <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                      <div style={{ flex: 1, minWidth: 0 }}>
                        <div style={{ fontSize: 13, fontWeight: 600, display: "flex", alignItems: "center", gap: 6 }}>
                          {categoryLabel(cat)}
                          {cat.is_builtin && (
                            <span style={{ fontSize: 10, fontWeight: 600, padding: "1px 6px", borderRadius: 8, background: "var(--bg-low)", color: "var(--on-variant)" }}>
                              <i className="ti ti-lock" style={{ fontSize: 10 }} /> Built-in
                            </span>
                          )}
                        </div>
                        <div style={{ fontSize: 11, color: "var(--outline)" }}>
                          <code>{cat.name}</code> · {count} template{count === 1 ? "" : "s"}
                        </div>
                      </div>
                      <button type="button" style={{ ...iconBtn, opacity: renameLock ? 0.35 : 1, cursor: renameLock ? "not-allowed" : "pointer" }}
                        disabled={!!renameLock || busy} title={renameLock || "Rename"} aria-label={`Rename ${categoryLabel(cat)}`}
                        onClick={() => startEdit(cat)}>
                        <i className="ti ti-pencil" style={{ fontSize: 15 }} />
                      </button>
                      <button type="button" style={{ ...iconBtn, color: "var(--error)", opacity: deleteLock ? 0.35 : 1, cursor: deleteLock ? "not-allowed" : "pointer" }}
                        disabled={!!deleteLock || busy} title={deleteLock || "Delete"} aria-label={`Delete ${categoryLabel(cat)}`}
                        onClick={() => setDeleting(cat)}>
                        <i className="ti ti-trash" style={{ fontSize: 15 }} />
                      </button>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </Modal>

      {deleting && (
        <Modal
          title="Delete category?"
          onClose={() => setDeleting(null)}
          closeDisabled={busy}
          zIndex={1100}
          footer={
            <>
              <button className="btn btn-ghost" onClick={() => setDeleting(null)} disabled={busy} suppressHydrationWarning>Cancel</button>
              <button className="btn btn-danger" onClick={() => void handleDelete()} disabled={busy} suppressHydrationWarning>
                {busy ? "Deleting…" : "Delete"}
              </button>
            </>
          }
        >
          <p style={{ margin: 0, fontSize: 13 }}>
            Delete the category <strong>“{categoryLabel(deleting)}”</strong>? This can&apos;t be undone.
          </p>
        </Modal>
      )}
    </>
  );
}
