"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints"
import { registeredOfficeAddress } from "@/lib/companyAddress";
import { type CompanyInfo } from "@/lib/emailPreview";
import { useEmailShellPreview } from "@/hooks/useEmailShellPreview";
import EditTemplateModal from "./_components/EditTemplateModal";
import BirthdayWishesCard from "./_components/BirthdayWishesCard";
import EmailTemplatesTabs, { type EmailTemplatesTab } from "./_components/EmailTemplatesTabs";
import EmailDesignPanel from "../email-design/_components/EmailDesignPanel";
import Modal from "@/components/Modal";
import { useT } from "@/hooks/useI18n";
import {
  EMAIL_TEMPLATES_BASE, EMAIL_TEMPLATE_CATEGORIES, emailTemplateDetail, emailTemplatePreview,
  flattenTemplates, TYPE_META, catValue,
  type ApiEmailTemplate, type ApiEmailTemplatesResponse, type ApiTemplateCategory, type TemplateForm,
} from "./_data";

const FALLBACK_META = { label: "Other", color: "var(--on-variant)", icon: "ti-tag" };

interface BrandingForm {
  company_name:   string;
  website:        string;
  official_phone: string;
}

const EMPTY_BRANDING: BrandingForm = {
  company_name: "", website: "", official_phone: "",
};

export default function EmailTemplatesPage() {
  const router = useRouter();
  const t = useT();

  const [templates,    setTemplates]    = useState<ApiEmailTemplate[]>([]);
  const [loading,      setLoading]      = useState(true);
  const [error,        setError]        = useState<string | null>(null);
  const [categories,   setCategories]   = useState<ApiTemplateCategory[]>([]);

  const [editing,        setEditing]        = useState<ApiEmailTemplate | null | "add">(null);
  const [viewing,        setViewing]        = useState<ApiEmailTemplate | null>(null);
  const [previewBody,    setPreviewBody]    = useState<string | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);

  const [company, setCompany] = useState<CompanyInfo | null>(null);
  const [tab, setTab] = useState<EmailTemplatesTab>("templates");

  // ── Branding state ──────────────────────────────────────────────────────────
  const [brandingOpen,   setBrandingOpen]   = useState(false);
  const [brandingForm,   setBrandingForm]   = useState<BrandingForm>(EMPTY_BRANDING);
  const [brandingSaving, setBrandingSaving] = useState(false);
  const [logoFile,       setLogoFile]       = useState<File | null>(null);
  const [logoPreview,    setLogoPreview]    = useState<string | null>(null);
  const logoInputRef = useRef<HTMLInputElement>(null);

  const [saving, setSaving] = useState(false);
  const [search, setSearch] = useState("");
  const [toast,  setToast]  = useState<{ msg: string; ok: boolean } | null>(null);

  useEffect(() => { loadData(); loadCategories(); loadCompany(); }, []);
  // Old Email Design links arrive here as ?tab=design.
  useEffect(() => { if (new URLSearchParams(window.location.search).get("tab") === "design") setTab("design"); }, []);

  async function loadCompany() {
    try {
      const res = await clientApi.get<{ data: CompanyInfo }>(API.settings.company);
      const data = res.data?.data ?? null;
      setCompany(data);
      if (data) {
        setBrandingForm({
          company_name:   data.company_name   ?? "",
          website:        data.website        ?? "",
          official_phone: data.official_phone ?? "",
        });
      }
    } catch { /* preview falls back gracefully */ }
  }

  async function loadCategories() {
    try {
      const res  = await clientApi.get(EMAIL_TEMPLATE_CATEGORIES);
      const data = res.data?.data ?? res.data;
      const cats = Array.isArray(data) ? data : (Array.isArray(data?.results) ? data.results : []);
      setCategories(cats);
    } catch { /* silently fall back */ }
  }

  function showToast(msg: string, ok = true) {
    setToast({ msg, ok });
    setTimeout(() => setToast(null), 3500);
  }

  async function loadData() {
    setLoading(true);
    setError(null);
    try {
      const res = await clientApi.get(EMAIL_TEMPLATES_BASE);
      const envelope = res.data?.data;
      const grouped  = (envelope?.results ?? envelope) as ApiEmailTemplatesResponse;
      setTemplates(flattenTemplates(grouped));
    } catch (err: unknown) {
      setError((err as { message?: string }).message ?? t("Failed to load email templates"));
    } finally {
      setLoading(false);
    }
  }

  // ── Branding save ───────────────────────────────────────────────────────────

  async function saveBranding() {
    setBrandingSaving(true);
    try {
      const fd = new FormData();
      fd.append("company_name",   brandingForm.company_name);
      fd.append("website",        brandingForm.website);
      fd.append("official_phone", brandingForm.official_phone);
      if (logoFile) fd.append("logo", logoFile, logoFile.name);

      const res = await clientApi.patch<{ data: CompanyInfo }>(API.settings.company, fd);
      const updated = res.data?.data;
      if (updated) {
        setCompany(updated);
        setBrandingForm({
          company_name:   updated.company_name   ?? "",
          website:        updated.website        ?? "",
          official_phone: updated.official_phone ?? "",
        });
      }
      setLogoFile(null);
      setLogoPreview(null);
      setBrandingOpen(false);
      showToast(t("Email branding updated"));
    } catch (err: unknown) {
      showToast((err as { message?: string }).message ?? t("Failed to save branding"), false);
    } finally {
      setBrandingSaving(false);
    }
  }

  function handleLogoChange(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setLogoFile(file);
    const url = URL.createObjectURL(file);
    setLogoPreview(url);
  }

  function cancelBranding() {
    setBrandingOpen(false);
    setLogoFile(null);
    setLogoPreview(null);
    if (company) {
      setBrandingForm({
        company_name:   company.company_name   ?? "",
        website:        company.website        ?? "",
        official_phone: company.official_phone ?? "",
      });
    }
  }

  // Derived footer text (mirrors emailPreview.ts)
  const footerAddr   = registeredOfficeAddress(company);
  const footerParts  = [footerAddr, company?.website].filter(Boolean);
  const footerText   = footerParts.join("  |  ") || company?.company_name || "—";
  const previewHtml  = useEmailShellPreview(previewBody ?? viewing?.body ?? "", company);
  const currentLogo  = logoPreview ?? company?.logo_url ?? company?.logo ?? "";

  // ── Template CRUD ───────────────────────────────────────────────────────────

  async function handleCreate(form: TemplateForm) {
    setSaving(true);
    try {
      const fd = new FormData();
      fd.append("name",                form.name);
      fd.append("display_name",        form.display_name);
      fd.append("template_type",       form.template_type);
      fd.append("subject",             form.subject);
      fd.append("body",                form.body);
      fd.append("available_variables", JSON.stringify(form.available_variables));
      form.attachments.forEach(f => fd.append("attachments", f, f.name));
      const res = await clientApi.post(EMAIL_TEMPLATES_BASE, fd);
      const created: ApiEmailTemplate = res.data.data ?? res.data;
      setTemplates(prev => [...prev, created]);
      setEditing(null);
      showToast(t("Email template created"));
    } catch (err: unknown) {
      showToast((err as { message?: string }).message ?? t("Failed to create template"), false);
    } finally {
      setSaving(false);
    }
  }

  async function handleUpdate(form: TemplateForm) {
    if (!editing || editing === "add") return;
    const target = editing as ApiEmailTemplate;
    setSaving(true);
    try {
      const fd = new FormData();
      fd.append("subject",             form.subject);
      fd.append("body",                form.body);
      fd.append("available_variables", JSON.stringify(form.available_variables));
      form.attachments.forEach(f => fd.append("attachments", f, f.name));
      await clientApi.patch(emailTemplateDetail(target.id), fd);
      setTemplates(prev => prev.map(t => t.id === target.id ? { ...t, subject: form.subject, body: form.body } : t));
      setEditing(null);
      showToast(t("Email template updated"));
    } catch (err: unknown) {
      showToast((err as { message?: string }).message ?? t("Failed to update template"), false);
    } finally {
      setSaving(false);
    }
  }

  async function handleToggleActive(template: ApiEmailTemplate) {
    const next = !template.is_active;
    setTemplates(prev => prev.map(t => t.id === template.id ? { ...t, is_active: next } : t));
    try {
      await clientApi.patch(emailTemplateDetail(template.id), { is_active: next });
      showToast(next ? t("Template activated") : t("Template deactivated"));
    } catch (err: unknown) {
      setTemplates(prev => prev.map(t => t.id === template.id ? { ...t, is_active: !next } : t));
      showToast((err as { message?: string }).message ?? t("Failed to update template"), false);
    }
  }

  async function openPreview(template: ApiEmailTemplate) {
    setViewing(template);
    setPreviewBody(null);
    setPreviewLoading(true);
    try {
      const res  = await clientApi.get(emailTemplatePreview(template.id));
      const body = res.data.data?.preview ?? res.data?.preview ?? template.body;
      setPreviewBody(body);
    } catch {
      setPreviewBody(template.body);
    } finally {
      setPreviewLoading(false);
    }
  }

  // ── Filtering + grouping ───────────────────────────────────────────────────

  const q = search.toLowerCase();
  const filtered = templates.filter(t =>
    (t.display_name ?? "").toLowerCase().includes(q) ||
    (t.template_type_display ?? "").toLowerCase().includes(q) ||
    (t.description ?? "").toLowerCase().includes(q)
  );

  const typeGroups = filtered.reduce<Record<string, ApiEmailTemplate[]>>((acc, t) => {
    (acc[t.template_type] ??= []).push(t);
    return acc;
  }, {});

  const catByCode    = Object.fromEntries(categories.map(c => [catValue(c), c]));
  const catCodes     = categories.map(c => catValue(c));
  const extraTypes   = Object.keys(typeGroups).filter(t => !catCodes.includes(t));
  const orderedTypes = [...catCodes.filter(code => typeGroups[code]), ...extraTypes];

  const isAddMode    = editing === "add";
  const editTemplate = editing && editing !== "add" ? editing : null;

  if (tab === "design") {
    return (
      <>
        <div className="page-header">
          <div>
            <div className="page-title">{t("Email Templates")}</div>
            <div className="page-sub">{t("Customize transactional email messages sent by Aira HRMS")}</div>
          </div>
          <div className="page-actions">
            <button className="btn btn-ghost" onClick={() => router.push("/dashboard/settings")} suppressHydrationWarning>
              <i className="ti ti-arrow-left" /> {t("Back")}
            </button>
          </div>
        </div>
        <EmailTemplatesTabs tab={tab} onChange={setTab} />
        <EmailDesignPanel />
      </>
    );
  }

  return (
    <>
      {/* Toast */}
      {toast && (
        <div className="et-toast" style={{ position: "fixed", top: 16, right: 20, zIndex: 9999, display: "flex", alignItems: "center", gap: 10, padding: "12px 18px", background: toast.ok ? "var(--success-c)" : "var(--error-c)", border: `1px solid ${toast.ok ? "var(--success)" : "var(--error)"}`, borderRadius: "var(--radius)", boxShadow: "var(--shadow-md)", fontSize: 13, color: toast.ok ? "var(--success)" : "var(--error)", animation: "slideIn 0.2s ease" }}>
          <i className={`ti ${toast.ok ? "ti-circle-check" : "ti-alert-circle"}`} style={{ fontSize: 16 }} />
          {toast.msg}
        </div>
      )}

      {/* Page header */}
      <div className="page-header">
        <div>
          <div className="page-title">{t("Email Templates")}</div>
          <div className="page-sub">{t("Customize transactional email messages sent by Aira HRMS")}</div>
        </div>
        <div className="page-actions">
          <button className="btn btn-ghost" onClick={() => router.push("/dashboard/settings")} suppressHydrationWarning>
            <i className="ti ti-arrow-left" /> {t("Back")}
          </button>
          <button className="btn btn-filled btn-sm" onClick={() => setEditing("add")} suppressHydrationWarning>
            <i className="ti ti-plus" /> {t("Add Template")}
          </button>
        </div>
      </div>

      <EmailTemplatesTabs tab={tab} onChange={setTab} />

      {/* ── Email Branding Card ── */}
      <div style={{ background: "var(--surface)", border: "1px solid var(--outline-v)", borderRadius: "var(--radius)", marginBottom: 24, overflow: "hidden" }}>
        {/* Card header */}
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", padding: "14px 18px", borderBottom: "1px solid var(--outline-v)" }}>
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <i className="ti ti-palette" style={{ fontSize: 16, color: "var(--primary)" }} />
            <span style={{ fontSize: 13, fontWeight: 600 }}>{t("Email Header & Footer")}</span>
            <span style={{ fontSize: 11, color: "var(--on-variant)", marginLeft: 4 }}>{t("Applied to every outgoing email")}</span>
          </div>
          {!brandingOpen && (
            <button className="btn btn-ghost btn-sm" onClick={() => setBrandingOpen(true)} suppressHydrationWarning>
              <i className="ti ti-pencil" style={{ fontSize: 13 }} /> {t("Edit")}
            </button>
          )}
        </div>

        {/* Preview row — always visible */}
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 0 }}>
          {/* Header preview */}
          <div style={{ padding: "20px 24px", borderRight: "1px solid var(--outline-v)" }}>
            <div style={{ fontSize: 11, fontWeight: 600, color: "var(--on-variant)", textTransform: "uppercase", letterSpacing: "0.06em", marginBottom: 10 }}>{t("Header")}</div>
            <div style={{ background: "var(--surface)", borderRadius: 6, padding: "16px 20px", textAlign: "center", borderBottom: "3px solid #4f46e5", boxShadow: "0 1px 4px rgba(0,0,0,0.06)" }}>
              {currentLogo ? (
                <img src={currentLogo} alt={company?.company_name ?? t("Logo")} style={{ maxHeight: 60, maxWidth: 200, objectFit: "contain" }} />
              ) : (
                <span style={{ fontSize: 16, fontWeight: 700, color: "#1a1a2e" }}>{company?.company_name ?? t("[Company Name]")}</span>
              )}
            </div>
          </div>

          {/* Footer preview */}
          <div style={{ padding: "20px 24px" }}>
            <div style={{ fontSize: 11, fontWeight: 600, color: "var(--on-variant)", textTransform: "uppercase", letterSpacing: "0.06em", marginBottom: 10 }}>{t("Footer")}</div>
            <div style={{ background: "#f8f8fb", borderRadius: 6, padding: "14px 20px", textAlign: "center", border: "1px solid #eee", boxShadow: "0 1px 4px rgba(0,0,0,0.04)" }}>
              <span style={{ fontSize: 12, color: "#888", lineHeight: 1.6 }}>{footerText}</span>
            </div>
          </div>
        </div>

        {/* Inline edit form */}
        {brandingOpen && (
          <div style={{ padding: "20px 24px", borderTop: "1px solid var(--outline-v)", background: "var(--bg)" }}>
            <div style={{ fontSize: 13, fontWeight: 600, marginBottom: 16, color: "var(--on-bg)" }}>{t("Edit Email Branding")}</div>

            {/* Logo upload */}
            <div style={{ marginBottom: 16 }}>
              <label style={{ fontSize: 12, fontWeight: 500, color: "var(--on-variant)", display: "block", marginBottom: 6 }}>{t("Logo")}</label>
              <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
                {currentLogo && (
                  <img src={currentLogo} alt={t("Logo")} style={{ height: 44, maxWidth: 140, objectFit: "contain", borderRadius: 4, border: "1px solid var(--outline-v)", background: "var(--surface)", padding: 4 }} />
                )}
                <input ref={logoInputRef} type="file" accept="image/*" style={{ display: "none" }} onChange={handleLogoChange} />
                <button className="btn btn-ghost btn-sm" onClick={() => logoInputRef.current?.click()} suppressHydrationWarning>
                  <i className="ti ti-upload" style={{ fontSize: 13 }} /> {currentLogo ? t("Change Logo") : t("Upload Logo")}
                </button>
                {logoFile && <span style={{ fontSize: 12, color: "var(--on-variant)" }}>{logoFile.name}</span>}
              </div>
            </div>

            {/* Text fields grid */}
            <div className="et-branding-grid">
              {([
                ["company_name",   "Company Name",   "text"],
                ["website",        "Website URL",    "text"],
                ["official_phone", "Phone",          "tel"],
              ] as [keyof BrandingForm, string, string][]).map(([field, label, type]) => (
                <div key={field}>
                  <label style={{ fontSize: 12, fontWeight: 500, color: "var(--on-variant)", display: "block", marginBottom: 5 }}>{t(label)}</label>
                  <input
                    type={type}
                    className="field-input"
                    value={brandingForm[field]}
                    onChange={e => setBrandingForm(prev => ({ ...prev, [field]: e.target.value }))}
                    suppressHydrationWarning
                  />
                </div>
              ))}
            </div>

            {/* The footer address is the company's registered office: it is changed in Settings > Company, never here. */}
            <div style={{ marginTop: 16 }}>
              <label style={{ fontSize: 12, fontWeight: 500, color: "var(--on-variant)", display: "block", marginBottom: 5 }}>{t("Registered address (from Company settings)")}</label>
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12, flexWrap: "wrap", fontSize: 13 }}>
                <span>{footerAddr || "—"}</span>
                <button className="btn btn-ghost btn-sm" onClick={() => router.push("/dashboard/settings/company")} suppressHydrationWarning>
                  {t("Edit in Company settings")}
                </button>
              </div>
            </div>

            <div style={{ display: "flex", gap: 8, marginTop: 18, justifyContent: "flex-end" }}>
              <button className="btn btn-ghost btn-sm" onClick={cancelBranding} disabled={brandingSaving} suppressHydrationWarning>{t("Cancel")}</button>
              <button className="btn btn-filled btn-sm" onClick={saveBranding} disabled={brandingSaving} suppressHydrationWarning>
                {brandingSaving ? <><i className="ti ti-loader-2" style={{ animation: "spin 1s linear infinite" }} /> {t("Saving…")}</> : t("Save Branding")}
              </button>
            </div>
          </div>
        )}
      </div>

      <BirthdayWishesCard showToast={showToast} />

      {/* Search */}
      <div style={{ marginBottom: 20 }}>
        <div className="et-search-wrap" style={{ position: "relative" }}>
          <i className="ti ti-search" style={{ position: "absolute", left: 12, top: "50%", transform: "translateY(-50%)", fontSize: 15, color: "var(--outline)", pointerEvents: "none" }} />
          <input className="field-input" placeholder={t("Search templates…")} value={search}
            onChange={e => setSearch(e.target.value)} style={{ paddingLeft: 36 }} suppressHydrationWarning />
        </div>
      </div>

      {/* Loading */}
      {loading && (
        <div style={{ display: "flex", alignItems: "center", justifyContent: "center", height: 260, gap: 10, color: "var(--on-variant)" }}>
          <i className="ti ti-loader-2" style={{ fontSize: 24, animation: "spin 1s linear infinite" }} /> {t("Loading templates…")}
        </div>
      )}

      {/* Error */}
      {!loading && error && (
        <div className="alert alert-error mb-24">
          <i className="ti ti-alert-circle" />
          <div>
            <strong>{t("Failed to load")}</strong> — {error}
            <div style={{ marginTop: 8 }}><button className="btn btn-ghost btn-sm" onClick={loadData} suppressHydrationWarning>{t("Retry")}</button></div>
          </div>
        </div>
      )}

      {/* No search match */}
      {!loading && !error && templates.length > 0 && filtered.length === 0 && (
        <div style={{ textAlign: "center", padding: "32px", color: "var(--on-variant)" }}>
          <i className="ti ti-search-off" style={{ fontSize: 32, opacity: 0.3, display: "block", marginBottom: 10 }} />
          {t("No templates match \"{search}\"", { search })}
        </div>
      )}

      {/* Grouped sections */}
      {!loading && !error && filtered.length > 0 && (
        <div style={{ display: "flex", flexDirection: "column", gap: 28 }}>
          {orderedTypes.map(type => {
            const group = typeGroups[type];
            if (!group?.length) return null;
            const cat  = catByCode[type];
            const meta = (TYPE_META as Record<string, { label: string; color: string; icon: string }>)[type] ?? { ...FALLBACK_META, label: cat?.name ?? type };
            return (
              <div key={type}>
                <div style={{ display: "flex", alignItems: "center", gap: 10, padding: "10px 16px", marginBottom: 12, background: meta.color, borderRadius: "var(--radius)" }}>
                  <i className={`ti ${meta.icon}`} style={{ fontSize: 16, color: "#fff" }} />
                  <span style={{ fontSize: 13, fontWeight: 600, color: "#fff" }}>{t("{label} Templates", { label: t(meta.label) })}</span>
                  <span style={{ marginLeft: "auto", fontSize: 12, color: "rgba(255,255,255,0.75)" }}>
                    {group.length !== 1 ? t("{count} templates", { count: group.length }) : t("{count} template", { count: group.length })}
                  </span>
                </div>

                <div className="et-cards-grid" style={{ display: "grid", gap: 10 }}>
                  {group.map(template => (
                    <div key={template.id} className="et-card" style={{
                      background: "var(--surface)", border: "1px solid var(--outline-v)",
                      borderRadius: "var(--radius)", padding: "14px 16px",
                      display: "flex", alignItems: "flex-start", gap: 12,
                      opacity: template.is_active ? 1 : 0.6,
                    }}>
                      <div style={{ width: 36, height: 36, borderRadius: 8, background: `${meta.color}15`, display: "flex", alignItems: "center", justifyContent: "center", flexShrink: 0, marginTop: 1 }}>
                        <i className={`ti ${meta.icon}`} style={{ fontSize: 15, color: meta.color }} />
                      </div>
                      <div className="et-card-body" style={{ flex: 1, minWidth: 0 }}>
                        <div style={{ fontSize: 13, fontWeight: 600, color: "var(--on-bg)", marginBottom: 2, cursor: "pointer" }}
                          onClick={() => setEditing(template)}>
                          {template.display_name}
                        </div>
                        <div style={{ fontSize: 11, color: "var(--on-variant)", lineHeight: 1.5, marginBottom: 6 }}>
                          {template.description}
                        </div>
                        <div style={{ fontSize: 11, color: "var(--outline)", fontFamily: "ui-monospace, monospace", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                          {template.subject}
                        </div>
                      </div>
                      <div className="et-card-actions" style={{ display: "flex", gap: 3, flexShrink: 0, marginTop: 2, alignItems: "center" }}>
                        <button className="btn btn-ghost btn-sm" title={t("Preview")} onClick={() => openPreview(template)} style={{ padding: "4px 7px" }} suppressHydrationWarning aria-label={t("Preview")}>
                          <i className="ti ti-eye" style={{ fontSize: 14 }} />
                        </button>
                        <button className="btn btn-ghost btn-sm" title={t("Design layout")} onClick={() => router.push(`/dashboard/settings/email-templates/${template.id}/design`)} style={{ padding: "4px 7px" }} suppressHydrationWarning aria-label={t("Design layout")}>
                          <i className="ti ti-layout-board" style={{ fontSize: 14 }} />
                        </button>
                        <button className="btn btn-ghost btn-sm" title={t("Edit")} onClick={() => setEditing(template)} style={{ padding: "4px 7px" }} suppressHydrationWarning aria-label={t("Edit")}>
                          <i className="ti ti-pencil" style={{ fontSize: 14 }} />
                        </button>
                        <button
                          title={template.is_active ? t("Deactivate") : t("Activate")}
                          onClick={() => handleToggleActive(template)}
                          suppressHydrationWarning
                          style={{
                            width: 34, height: 20, borderRadius: 10, border: "none", cursor: "pointer",
                            background: template.is_active ? "var(--primary)" : "var(--outline-v)",
                            position: "relative", flexShrink: 0, transition: "background 0.2s",
                            marginLeft: 2,
                          }}
                        >
                          <span style={{
                            position: "absolute", top: 3, left: template.is_active ? 17 : 3,
                            width: 14, height: 14, borderRadius: "50%", background: "var(--surface)",
                            transition: "left 0.2s", boxShadow: "0 1px 3px rgba(0,0,0,0.2)",
                          }} />
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Edit / Add modal */}
      {editing !== null && (
        <EditTemplateModal
          template={isAddMode ? null : editTemplate}
          saving={saving}
          onClose={() => setEditing(null)}
          onSave={isAddMode ? handleCreate : handleUpdate}
        />
      )}

      {/* Preview modal */}
      {viewing && (
        <Modal
          title={<>{t("Preview")} — {viewing.display_name}<div style={{ fontSize: 12, color: "var(--on-variant)", marginTop: 2, fontWeight: 400 }}>{t("Subject:")} <strong>{viewing.subject}</strong></div></>}
          onClose={() => setViewing(null)}
          size="lg"
          maxWidth={680}
          footer={
            <>
              <button className="btn btn-ghost" onClick={() => setViewing(null)} suppressHydrationWarning>{t("Close")}</button>
              <button className="btn btn-filled" onClick={() => { setViewing(null); setEditing(viewing); }} suppressHydrationWarning>
                <i className="ti ti-pencil" /> {t("Edit Template")}
              </button>
            </>
          }
        >
          {previewLoading ? (
            <div style={{ display: "flex", alignItems: "center", gap: 8, padding: "24px 0", color: "var(--on-variant)", justifyContent: "center" }}>
              <i className="ti ti-loader-2" style={{ fontSize: 20, animation: "spin 1s linear infinite" }} /> {t("Loading preview…")}
            </div>
          ) : (
            <iframe
              srcDoc={previewHtml}
              sandbox="allow-same-origin"
              style={{ width: "100%", height: 420, border: "1px solid var(--outline-v)", borderRadius: "var(--radius)", display: "block" }}
              title={t("Email preview")}
            />
          )}
        </Modal>
      )}

      <style>{`
        @keyframes spin    { to { transform: rotate(360deg); } }
        @keyframes slideIn { from { opacity: 0; transform: translateX(12px); } to { opacity: 1; transform: translateX(0); } }

        .et-cards-grid { grid-template-columns: minmax(0, 1fr); }
        @media (min-width: 560px)  { .et-cards-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
        @media (min-width: 1100px) { .et-cards-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); } }
        .et-card { min-width: 0; }

        .et-search-wrap { max-width: 100%; }
        @media (min-width: 560px) { .et-search-wrap { max-width: 360px; } }

        .et-branding-grid {
          display: grid;
          grid-template-columns: 1fr 1fr;
          gap: 12px 16px;
        }
        @media (max-width: 560px) { .et-branding-grid { grid-template-columns: 1fr; } }

        @media (max-width: 500px) {
          .et-card { padding: 10px 12px !important; gap: 8px !important; flex-wrap: wrap; }
          .et-card-body { min-width: 0; width: 100%; }
          .et-card-actions { margin-top: 0 !important; margin-left: auto; }
        }

        @media (max-width: 480px) {
          .et-toast { left: 8px !important; right: 8px !important; top: 8px !important; width: auto !important; }
        }
      `}</style>
    </>
  );
}
