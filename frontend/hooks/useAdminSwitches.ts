"use client";

// Loads one of the in-app switch screens (Face ID upgrades, Voice assistant) and keeps the admin's changes as a DRAFT:
// flipping a switch only changes what the screen shows. Nothing reaches the app until save() - one PATCH with only the
// fields that really changed (one audit entry). discard() drops the draft. After a save the server answers with the
// full, current state (including what is really in effect), which replaces what is shown.
// A change that lowers a protection (lib/adminSwitchReasonRules.ts) needs a written reason: needsReason turns true, the
// card shows the reason field, and save() refuses to send until it is filled in. The reason goes with the PATCH as
// `reason` and the server keeps it in the audit log (the server refuses such a change without one, too).
import { useCallback, useMemo, useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { usePermission } from "@/hooks/usePermission";
import { useToast } from "@/components/ToastProvider";
import clientApi from "@/lib/clientApi";
import { tr } from "@/lib/i18n/tr";
import { lowersProtectionRuleFor, type LowersProtection } from "@/lib/adminSwitchReasonRules";

type NormalisedError = { message?: string };

export interface AdminSwitches<T> {
  /** What is saved on the server (and so in effect), or null while loading. */
  saved: T | null;
  /** What the screen shows: the saved values with the unsaved changes on top. */
  draft: T | null;
  loading: boolean;
  error: string | null;
  /** settings.edit: may change the switches (settings.view alone shows them, read-only). */
  canEdit: boolean;
  /** There are changes that are not saved yet. */
  isDirty: boolean;
  isSaving: boolean;
  /** Changes the draft only. */
  change: (patch: Partial<T>) => void;
  /** Drops the unsaved changes (and the reason typed for them). */
  discard: () => void;
  /** The unsaved changes lower a protection, so a written reason is required before saving. */
  needsReason: boolean;
  /** The reason typed for this change (sent as `reason` only while needsReason). */
  reason: string;
  setReason: (next: string) => void;
  /** Saves the changed fields; resolves true when saved (or nothing to save), false when refused. */
  save: () => Promise<boolean>;
}

export interface AdminSwitchesOptions {
  /** Overrides the screen's rule from lib/adminSwitchReasonRules.ts (tests, or a new screen). */
  lowersProtection?: LowersProtection;
}

/** The draft fields whose value differs from the saved one. */
function changedFields<T extends object>(saved: T, edits: Partial<T>): Partial<T> {
  const changed: Partial<T> = {};
  // Object.keys loses the key type; every key of edits is a key of T by construction (Partial<T>).
  for (const key of Object.keys(edits) as (keyof T)[]) {
    if (edits[key] !== saved[key]) changed[key] = edits[key];
  }
  return changed;
}

export function useAdminSwitches<T extends object>(url: string, options: AdminSwitchesOptions = {}): AdminSwitches<T> {
  const { showToast } = useToast();
  const canEdit = usePermission("settings.edit");
  const { data, loading, error } = useFetch<T>(url);
  const [savedOverride, setSavedOverride] = useState<T | null>(null);
  const [edits, setEdits] = useState<Partial<T>>({});
  const [isSaving, setIsSaving] = useState(false);
  const [reason, setReason] = useState("");
  const lowersProtection = options.lowersProtection ?? lowersProtectionRuleFor(url);

  const saved = savedOverride ?? data;
  const pending = useMemo(() => (saved ? changedFields(saved, edits) : {}), [saved, edits]);
  const isDirty = Object.keys(pending).length > 0;
  const draft = useMemo(() => (saved ? { ...saved, ...pending } : null), [saved, pending]);
  const needsReason = saved !== null && isDirty && lowersProtection(saved, pending);

  const change = useCallback((patch: Partial<T>) => setEdits(current => ({ ...current, ...patch })), []);
  const discard = useCallback(() => { setEdits({}); setReason(""); }, []);

  const save = useCallback(async () => {
    if (!isDirty) return true;
    const trimmedReason = reason.trim();
    if (needsReason && !trimmedReason) {
      showToast(tr("Please give a reason for turning this check off."), "error");
      return false;
    }
    setIsSaving(true);
    try {
      const response = await clientApi.patch(url, needsReason ? { ...pending, reason: trimmedReason } : pending);
      // The server answers in the standard envelope; its data is the full, current state of the same switches (T).
      const envelope = response.data as { message?: string; data?: T };
      if (envelope.data) setSavedOverride(envelope.data);
      setEdits({});
      setReason("");
      showToast(envelope.message ?? tr("Saved."), "success");
      return true;
    } catch (err: unknown) {
      // clientApi rejects with its normalised error ({ message }), which carries the server's own message.
      showToast((err as NormalisedError)?.message ?? tr("Could not save the change. Please try again."), "error");
      return false;
    } finally {
      setIsSaving(false);
    }
  }, [isDirty, needsReason, reason, pending, url, showToast]);

  return { saved, draft, loading, error, canEdit, isDirty, isSaving, change, discard, needsReason, reason, setReason, save };
}
