"use client";

// The signed-in person's saved views of the Employee Directory (columns, filters and sorting under a name). They are kept on
// the server for that person only, so they are there after the next sign-in and on any device.

import { useEffect, useEffectEvent, useRef, useState } from "react";
import type { AxiosResponse } from "axios";
import { confirmDialog, promptDialog } from "@/components/DialogProvider";
import { useToast } from "@/components/ToastProvider";
import { useApiErrors } from "@/hooks/useApiErrors";
import type { DirectoryLayoutState } from "@/hooks/useDirectoryLayout";
import { useFetch } from "@/hooks/useFetch";
import { useT } from "@/hooks/useI18n";
import { API } from "@/lib/api/endpoints";
import clientApi from "@/lib/clientApi";
import { isSameConfig, STANDARD_COLUMNS } from "@/lib/employeeDirectory";
import type { DirectoryConfig, DirectoryToolbar, SavedDirectoryView } from "@/types/employeeDirectory";

const STANDARD_CONFIG: DirectoryConfig = { columns: STANDARD_COLUMNS, filters: [], sort: null, toolbar: {} };

interface Options {
  layout: DirectoryLayoutState;
  toolbar: DirectoryToolbar;
  onApplyToolbar: (toolbar: DirectoryToolbar) => void;
}

export function useDirectoryViews({ layout, toolbar, onApplyToolbar }: Options) {
  const t = useT();
  const { showToast } = useToast();
  const { handleError } = useApiErrors();
  const { data, loading, refetchQuietly } = useFetch<SavedDirectoryView[]>(API.employees.directory.views);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [isSaving, setIsSaving] = useState(false);
  const views = data ?? [];
  const active = views.find(view => view.id === activeId) ?? null;
  const current: DirectoryConfig = { columns: layout.columns, filters: layout.filters, sort: layout.sort, toolbar };

  /** Shows a view; null is the standard table. */
  function apply(view: SavedDirectoryView | null) {
    const config = view?.config ?? STANDARD_CONFIG;
    layout.apply(config);
    onApplyToolbar(config.toolbar);
    setActiveId(view?.id ?? null);
  }

  // Once, when the views have arrived (or could not be loaded): start with the person's default view, then let the list load.
  const hasStarted = useRef(false);
  const start = useEffectEvent(() => {
    const preferred = views.find(view => view.is_default);
    if (preferred) apply(preferred);
    layout.markReady();
  });
  useEffect(() => {
    if (loading || hasStarted.current) return;
    hasStarted.current = true;
    start();
  }, [loading]);

  async function send(request: () => Promise<AxiosResponse<{ data?: SavedDirectoryView }>>, done: string): Promise<SavedDirectoryView | null> {
    setIsSaving(true);
    try {
      const response = await request();
      refetchQuietly();
      showToast(done, "success");
      return response.data.data ?? null;
    } catch (err: unknown) {
      handleError(err, t("Could not save the view. Please try again."));
      return null;
    } finally {
      setIsSaving(false);
    }
  }

  async function saveAs() {
    const name = await promptDialog({ title: t("Save as new view"), inputLabel: t("View name"), confirmLabel: t("Save") });
    if (name === null) return;
    const saved = await send(() => clientApi.post(API.employees.directory.views, { name, config: current }), t("View saved."));
    if (saved) setActiveId(saved.id);
  }

  async function saveChanges(view: SavedDirectoryView) {
    await send(() => clientApi.patch(API.employees.directory.view(view.id), { config: current }), t("View saved."));
  }

  async function rename(view: SavedDirectoryView) {
    const name = await promptDialog({ title: t("Rename {name}", { name: view.name }), inputLabel: t("View name"), initialValue: view.name, confirmLabel: t("Save") });
    if (name === null || name.trim() === view.name) return;
    await send(() => clientApi.patch(API.employees.directory.view(view.id), { name }), t("View saved."));
  }

  async function toggleDefault(view: SavedDirectoryView) {
    await send(() => clientApi.patch(API.employees.directory.view(view.id), { is_default: !view.is_default }), t("Default view changed."));
  }

  async function remove(view: SavedDirectoryView) {
    const isSure = await confirmDialog({
      title: t("Delete {name}", { name: view.name }), body: t("This saved view will be deleted. Employees are not affected."), confirmLabel: t("Delete"), danger: true,
    });
    if (!isSure) return;
    await send(() => clientApi.delete(API.employees.directory.view(view.id)), t("View deleted."));
    if (view.id === activeId) setActiveId(null);      // the table stays as it is; it just no longer has a name
  }

  return {
    views, active, isSaving,
    /** The table no longer shows exactly what the active view keeps. */
    isChanged: active !== null && !isSameConfig(current, active.config),
    apply, saveAs, saveChanges, rename, toggleDefault, remove,
  };
}

export type DirectoryViewsState = ReturnType<typeof useDirectoryViews>;
