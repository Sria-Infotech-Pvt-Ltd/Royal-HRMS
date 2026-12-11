"use client";

// Access is decided by the org chart: each Position carries its own permissions (Organization > a position >
// Permissions). This page only sets what EVERY employee can do regardless of seat — self-service such as
// requesting leave or viewing their own payslip.

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { useUrlTab } from "@/hooks/useUrlTab";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { useFetch } from "@/hooks/useFetch";
import { useT } from "@/hooks/useI18n";
import { usePermission } from "@/hooks/usePermission";
import PermissionMatrix from "@/components/PermissionMatrix";
import PersonAccessPanel from "@/components/PersonAccessPanel";
import PermissionTemplatesPanel from "@/components/settings/PermissionTemplatesPanel";
import PermissionStatCards from "@/components/settings/PermissionStatCards";
import PermissionChangeReview from "@/components/settings/PermissionChangeReview";
import { sensitiveOn } from "@/lib/permissionMatrixView";
import type { PermissionCatalogueItem } from "@/types/orgStructure";

interface Catalogue { results: Record<string, PermissionCatalogueItem[]> }
interface Baseline { codenames: string[] }

// Granting this to everyone would give every employee the keys to Settings, so it stays seat-only.
const LOCKED_CODENAMES = ["settings.edit"] as const;

const ACCESS_TABS = ["everyone", "person", "templates"] as const;

export default function AccessSettingsPage() {
  const router = useRouter();
  const t = useT();
  const canEdit = usePermission("settings.edit");
  const catalogue = useFetch<Catalogue>(`${API.permissions.list}?page_size=500`);
  const baseline = useFetch<Baseline>(API.access.baselinePermissions);
  const [granted, setGranted] = useState<Set<string>>(new Set());
  const [tab, setTab] = useUrlTab(ACCESS_TABS, "everyone");
  const [isSaving, setIsSaving] = useState(false);
  const [isReviewing, setIsReviewing] = useState(false);
  const [message, setMessage] = useState<{ text: string; isError: boolean } | null>(null);

  useEffect(() => {
    if (baseline.data) setGranted(new Set(baseline.data.codenames));
  }, [baseline.data]);

  function toggle(codename: string) {
    setGranted(previous => {
      const next = new Set(previous);
      if (next.has(codename)) next.delete(codename); else next.add(codename);
      return next;
    });
  }

  function toggleMany(codenames: string[], isOn: boolean) {
    setGranted(previous => {
      const next = new Set(previous);
      codenames.forEach(codename => { if (isOn) next.add(codename); else next.delete(codename); });
      return next;
    });
  }

  async function save() {
    setIsSaving(true);
    setMessage(null);
    try {
      await clientApi.put(API.access.baselinePermissions, { codenames: [...granted] });
      setMessage({ text: t("Saved. Takes effect the next time each person signs in."), isError: false });
      baseline.refetch();
    } catch (err: unknown) {
      setMessage({ text: (err as { message?: string })?.message ?? t("Could not save."), isError: true });
    } finally {
      setIsSaving(false);
    }
  }

  const modules = Object.entries(catalogue.data?.results ?? {}).sort(([a], [b]) => a.localeCompare(b));
  const permissionCount = modules.reduce((total, [, items]) => total + items.length, 0);
  const grantedCount = modules.reduce(
    (total, [, items]) => total + items.filter(item => granted.has(item.codename)).length,
    0,
  );

  // What differs from the saved baseline: the number the "unsaved changes" bar reports.
  const savedCodenames = useMemo(() => new Set(baseline.data?.codenames ?? []), [baseline.data]);
  const changedCount = useMemo(() => {
    let changed = 0;
    granted.forEach(codename => { if (!savedCodenames.has(codename)) changed += 1; });
    savedCodenames.forEach(codename => { if (!granted.has(codename)) changed += 1; });
    return changed;
  }, [granted, savedCodenames]);
  const hasUnsavedChanges = changedCount > 0;

  // Leaving with unsaved changes asks first.
  useEffect(() => {
    if (!hasUnsavedChanges) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [hasUnsavedChanges]);

  const isLoading = catalogue.loading || baseline.loading;
  const loadError = catalogue.error || baseline.error;
  const catalogueByModule = catalogue.data?.results ?? {};

  return (
    <div className="mx-auto w-full max-w-6xl space-y-6 pb-8">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <button className="btn btn-ghost" type="button" onClick={() => router.push("/dashboard/settings")}>
          <i className="ti ti-arrow-left" /> {t("Back to Settings")}
        </button>
        {canEdit && tab === "everyone" && (
          <button className="btn btn-filled" type="button" onClick={save} disabled={isSaving || isLoading}>
            <i className={`ti ${isSaving ? "ti-loader-2 animate-spin" : "ti-device-floppy"}`} />
            {isSaving ? t("Saving…") : t("Save baseline")}
          </button>
        )}
      </div>

      <header>
        <h1 className="text-2xl font-bold text-[var(--on-bg)]">{t("Permissions")}</h1>
        <p className="mt-2 max-w-3xl text-sm leading-6 text-[var(--on-variant)]">
          {t("Everyone gets the baseline. On top of that, each person gets the access of the position they hold (set in")}{" "}
          <Link className="font-semibold text-[var(--primary)] hover:underline" href="/dashboard/org-chart">{t("Organization")}</Link>{t("), plus any extra access you give them personally.")}
        </p>
      </header>

      <div className="grid gap-2 rounded-xl border border-[var(--outline-v)] bg-[var(--bg-low)] p-3 text-xs leading-5 text-[var(--on-variant)] sm:grid-cols-3">
        <p><strong className="text-[var(--on-bg)]">{t("Everyone")}</strong> — {t("what every employee can do, no matter their position.")}</p>
        <p><strong className="text-[var(--on-bg)]">{t("One person")}</strong> — {t("extra access for just one specific employee, on top of their position.")}</p>
        <p><strong className="text-[var(--on-bg)]">{t("Bulk apply (Templates)")}</strong> — {t("give the same permissions to many positions at once, e.g. every manager.")}</p>
      </div>

      <div className="tabs" role="tablist">
        <button role="tab" aria-selected={tab === "everyone"} className={`tab${tab === "everyone" ? " active" : ""}`} onClick={() => setTab("everyone")}>
          <i className="ti ti-users-group mr-1.5" />{t("Everyone")}
        </button>
        <button role="tab" aria-selected={tab === "person"} className={`tab${tab === "person" ? " active" : ""}`} onClick={() => setTab("person")}>
          <i className="ti ti-user-check mr-1.5" />{t("One person")}
        </button>
        <button role="tab" aria-selected={tab === "templates"} className={`tab${tab === "templates" ? " active" : ""}`} onClick={() => setTab("templates")}>
          <i className="ti ti-stack-2 mr-1.5" />{t("Bulk apply (Templates)")}
        </button>
      </div>

      {loadError && <div className="alert alert-error" role="alert">{loadError}</div>}
      {message && <div className={`alert ${message.isError ? "alert-error" : "alert-success"}`} role="status">{message.text}</div>}

      {isLoading ? (
        <p className="py-10 text-center text-sm text-[var(--on-variant)]">
          <i className="ti ti-loader-2 mr-2 animate-spin text-[var(--primary)]" />{t("Loading permissions…")}
        </p>
      ) : loadError ? null : tab === "person" ? (
        <PersonAccessPanel catalogue={catalogueByModule} canEdit={canEdit} />
      ) : tab === "templates" ? (
        <PermissionTemplatesPanel catalogue={catalogueByModule} canEdit={canEdit} />
      ) : modules.length === 0 ? (
        <p className="py-10 text-center text-sm text-[var(--on-variant)]">{t("No permissions are available.")}</p>
      ) : (
        <>
          <p className="text-sm text-[var(--on-variant)]">
            {t("What every employee can do, whatever their position. Changes take effect the next time each person signs in.")}
          </p>
          <PermissionStatCards
            granted={grantedCount} total={permissionCount} sensitive={sensitiveOn(modules, granted)}
            modulesFullyOn={modules.filter(([, items]) => items.every(item => granted.has(item.codename))).length} moduleCount={modules.length}
            changed={changedCount}
          />
          <PermissionMatrix
            isAdvanced
            modules={modules}
            granted={granted}
            onToggle={toggle}
            onToggleMany={toggleMany}
            lockedCodenames={LOCKED_CODENAMES}
            isReadOnly={!canEdit}
          />
          {!canEdit && <p className="text-center text-xs text-[var(--on-variant)]">{t("You have read-only access to baseline permissions.")}</p>}
          {canEdit && hasUnsavedChanges && (
            <div className="sticky bottom-4 z-30 space-y-2 rounded-2xl border px-4 py-3 shadow-lg" role="status"
              style={{ background: "var(--surface)", borderColor: "var(--primary)" }}>
              {isReviewing && <PermissionChangeReview modules={modules} granted={granted} saved={savedCodenames} />}
              <div className="flex flex-wrap items-center justify-between gap-3">
                <span className="text-sm font-semibold text-[var(--on-bg)]">
                  <i className="ti ti-pencil mr-2 text-[var(--primary)]" />{changedCount === 1 ? t("{count} unsaved change", { count: changedCount }) : t("{count} unsaved changes", { count: changedCount })}
                </span>
                <span className="flex flex-wrap gap-2">
                  <button className="btn btn-ghost" type="button" onClick={() => setIsReviewing(open => !open)} aria-expanded={isReviewing}>
                    <i className={`ti ${isReviewing ? "ti-chevron-down" : "ti-list-details"}`} /> {isReviewing ? t("Hide changes") : t("Review changes")}
                  </button>
                  <button className="btn btn-ghost" type="button" onClick={() => { setGranted(new Set(savedCodenames)); setIsReviewing(false); }} disabled={isSaving}>
                    <i className="ti ti-arrow-back-up" /> {t("Discard")}
                  </button>
                  <button className="btn btn-filled" type="button" onClick={save} disabled={isSaving}>
                    <i className={`ti ${isSaving ? "ti-loader-2 animate-spin" : "ti-device-floppy"}`} /> {isSaving ? t("Saving…") : t("Save baseline")}
                  </button>
                </span>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
}
