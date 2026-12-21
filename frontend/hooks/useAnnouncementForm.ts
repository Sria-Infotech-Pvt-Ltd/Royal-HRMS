"use client";

// State and submit logic for the create/edit announcement form (components in app/dashboard/announcements/AnnouncementForm*.tsx).
// One request per button press: a second press while one is on its way is ignored, and the buttons are disabled meanwhile.

import { useRef, useState } from "react";
import type { AxiosProgressEvent } from "axios";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { tr } from "@/lib/i18n/tr";
import { buildAnnouncementFormData, draftErrors, draftFromAnnouncement, emptyDraft, type AttachmentDraft } from "@/lib/announcementAttachments";
import {
  EMPTY_FORM, formFromAnnouncement, hasGoneOut, publishAtOf, requestFields, serverFieldErrors, validateForm,
  type FormErrors, type FormState, type SubmitKind,
} from "@/lib/announcementForm";
import { isAfter, publishResultMessage, splitLocal } from "@/lib/announcementLifecycle";
import type { Announcement } from "@/types/announcement";

interface Options {
  /** Settings administrators may target any branch; everyone else is locked to their own. */
  isOrgWide:  boolean;
  myBranchId: number | null;
  /** Called after a successful save with the message to show and the saved announcement. */
  onSaved:    (message: string, saved: Announcement | null) => void;
}

export function useAnnouncementForm({ isOrgWide, myBranchId, onSaved }: Options) {
  const [isOpen, setIsOpen] = useState(false);
  const [editTarget, setEditTarget] = useState<Announcement | null>(null);
  const [form, setForm] = useState<FormState>(EMPTY_FORM);
  const [errors, setErrors] = useState<FormErrors>({});
  const [saveError, setSaveError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState<SubmitKind | null>(null);
  const [attachmentDraft, setAttachmentDraft] = useState<AttachmentDraft>(emptyDraft);
  const [showLinkErrors, setShowLinkErrors] = useState(false);
  const [uploadProgress, setUploadProgress] = useState<number | null>(null);
  // When the form was opened: stands in for "now" when deciding whether the publish time is in the future (Publish vs Schedule).
  const [openedAt, setOpenedAt] = useState(0);
  const isBusy = useRef(false);

  // Branch-scoped (non-org-wide) posters are always locked to their own branch; org-wide posters default to "All".
  const ownBranchField = isOrgWide ? "" : (myBranchId != null ? String(myBranchId) : "");

  function reset(next: FormState, target: Announcement | null) {
    setEditTarget(target);
    setForm(next);
    setAttachmentDraft(target ? draftFromAnnouncement(target) : emptyDraft());
    setErrors({});
    setSaveError(null);
    setShowLinkErrors(false);
    setOpenedAt(Date.now());
    setIsOpen(true);
  }

  const openCreate = () => reset({ ...EMPTY_FORM, target_branch: ownBranchField }, null);
  const openEdit = (announcement: Announcement) => reset(formFromAnnouncement(announcement, isOrgWide, ownBranchField), announcement);

  function close() {
    if (isBusy.current) return;
    setIsOpen(false);
    setEditTarget(null);
  }

  function setField<K extends keyof FormState>(key: K, value: FormState[K]) {
    setForm(previous => {
      const next = { ...previous, [key]: value };
      if (key === "visibility" && value !== "department") next.target_org_unit = "";
      if (key === "publish_date" && value && !previous.publish_time) next.publish_time = "09:00";   // a picked day starts at 09:00
      return next;
    });
    setErrors(previous => ({ ...previous, [key]: undefined }));
  }

  function check(): boolean {
    const found = validateForm(form, openedAt, editTarget ? splitLocal(editTarget.expires_at).date : undefined);
    setErrors(found);
    const attachmentProblems = draftErrors(attachmentDraft);
    setShowLinkErrors(attachmentProblems.length > 0);
    return Object.keys(found).length === 0 && attachmentProblems.length === 0;
  }

  async function submit(kind: SubmitKind) {
    if (isBusy.current || !check()) return;
    if (!isOrgWide && myBranchId == null) {
      setSaveError(tr("Your branch could not be resolved. Contact your administrator."));
      return;
    }
    isBusy.current = true;
    setSubmitting(kind);
    setSaveError(null);
    const hasFiles = attachmentDraft.newImages.length + attachmentDraft.newDocuments.length > 0;
    setUploadProgress(hasFiles ? 0 : null);
    try {
      const payload = buildAnnouncementFormData(requestFields(form, kind), attachmentDraft);
      // Longer timeout than the client default: saving with files, or publishing to the whole company, can take a while.
      const config = {
        timeout: 120000,
        onUploadProgress: (event: AxiosProgressEvent) => {
          if (event.total) setUploadProgress(Math.round((event.loaded * 100) / event.total));
        },
      };
      const response = editTarget
        ? await clientApi.put(API.announcements.detail(editTarget.id), payload, config)
        : await clientApi.post(API.announcements.list, payload, config);
      // The response envelope's data is the saved announcement (AnnouncementSerializer + publish_result); typed in types/announcement.ts.
      const saved = (response.data?.data ?? null) as Announcement | null;
      const message = saved?.publish_result
        ? publishResultMessage(saved.publish_result)
        : kind === "draft" ? tr("Draft saved.") : tr("Changes saved.");
      isBusy.current = false;
      setIsOpen(false);
      setEditTarget(null);
      onSaved(message, saved);
    } catch (caught: unknown) {
      const failure = caught as { message?: string; data?: unknown };
      setErrors(previous => ({ ...previous, ...serverFieldErrors(failure.data) }));
      setSaveError(failure.message ?? tr("Failed to save announcement."));
    } finally {
      isBusy.current = false;
      setSubmitting(null);
      setUploadProgress(null);
    }
  }

  const hasPublished = hasGoneOut(editTarget?.status);
  return {
    isOpen, editTarget, form, errors, saveError, submitting, attachmentDraft, showLinkErrors, uploadProgress,
    /** The announcement being edited has already gone out: only "Save Changes" is offered. */
    hasPublished,
    /** The publish time is later than when the form was opened: the main button says Schedule. */
    willSchedule: !hasPublished && isAfter(publishAtOf(form), openedAt),
    openCreate, openEdit, close, setField, setAttachmentDraft, submit,
  };
}

export type AnnouncementFormController = ReturnType<typeof useAnnouncementForm>;
