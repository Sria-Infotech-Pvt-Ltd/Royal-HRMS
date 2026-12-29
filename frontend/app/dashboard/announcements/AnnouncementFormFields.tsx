"use client";

// The fields of the create/edit announcement form. State and saving live in hooks/useAnnouncementForm.ts.

import SearchableSelect from "@/components/SearchableSelect";
import type { MasterListState } from "@/components/masterData/MasterDataHint";
import DateInput from "@/components/shared/DateInput";
import FieldError from "@/components/shared/FieldError";
import { useT } from "@/hooks/useI18n";
import type { AnnouncementFormController } from "@/hooks/useAnnouncementForm";
import { PRIORITIES } from "@/lib/announcementLifecycle";
import { formatDateTime } from "@/lib/formatDate";
import type { AnnouncementPriority, Branch, FormVisibility } from "@/types/announcement";
import type { OrgUnit } from "@/types/orgStructure";
import type { Category } from "@/lib/announcementCategories";
import AttachmentFields from "./AttachmentFields";
import { CATEGORIES, VISIBILITY_OPTIONS } from "./_data";

interface Props {
  controller: AnnouncementFormController;
  orgUnits:   OrgUnit[];
  branches:   Branch[];
  /** How the two lists above are doing: loading, failed, and how to load them again. */
  orgUnitList: MasterListState;
  branchList:  MasterListState;
  isOrgWide:  boolean;
  /** Whether the e-mail option is offered (posters only). */
  canEmail:   boolean;
}

type BooleanField = "is_pinned" | "notify_in_app" | "send_email";

const TEXTAREA_STYLE = { height: "auto", padding: "10px 12px", resize: "vertical" } as const;
const CHECK_STYLE = { display: "flex", alignItems: "center", gap: 8, cursor: "pointer", fontSize: 13 } as const;

export default function AnnouncementFormFields({ controller, orgUnits, branches, orgUnitList, branchList, isOrgWide, canEmail }: Props) {
  const t = useT();
  const { form, errors, setField, hasPublished, submitting, editTarget } = controller;
  const isBusy = submitting !== null;
  const required = <span className="req">*</span>;

  function check(key: BooleanField, label: string, icon: string, disabled = false) {
    return (
      <label style={{ ...CHECK_STYLE, opacity: disabled ? 0.6 : 1 }}>
        <input
          type="checkbox"
          checked={form[key]}
          disabled={disabled || isBusy}
          onChange={event => setField(key, event.target.checked)}
          style={{ accentColor: "var(--brand)" }}
        />
        <i className={`ti ${icon}`} aria-hidden="true" /> {t(label)}
      </label>
    );
  }

  // The <select> values below come from the typed option lists they render, so the casts in their onChange handlers are safe.
  return (
    <>
      {controller.saveError && <div className="alert alert-error" role="alert"><i className="ti ti-alert-circle" /> {controller.saveError}</div>}

      <div className={`f${errors.title ? " err" : ""}`}>
        <label htmlFor="ann-title">{t("Title")} {required}</label>
        <input id="ann-title" className="finput" value={form.title} maxLength={300} placeholder={t("e.g. Diwali Bonus Announced")}
          onChange={event => setField("title", event.target.value)} disabled={isBusy} autoFocus />
        <FieldError message={errors.title} />
      </div>

      <div className="g2">
        <div className="f">
          <label>{t("Company Code")}</label>
          {isOrgWide && !hasPublished ? (
            <SearchableSelect inputClassName="finput" value={form.target_branch} onChange={value => setField("target_branch", value)}
              disabled={form.visibility === "department" || isBusy} placeholder={t("All Company Codes")}
              master={form.visibility === "department" ? undefined : { kind: "branch", list: branchList }}
              options={branches.map(branch => ({ value: String(branch.id), label: `${branch.branch_name} (${branch.branch_code})` }))} />
          ) : (
            <div className="finput auto" style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <i className="ti ti-building" aria-hidden="true" />
              {branches.find(branch => String(branch.id) === form.target_branch)?.branch_name ?? (isOrgWide ? t("All Company Codes") : t("Not assigned"))}
            </div>
          )}
        </div>
        <div className="f">
          <label htmlFor="ann-visibility">{t("Visibility")} {required}</label>
          <select id="ann-visibility" className="finput" value={form.visibility} disabled={hasPublished || isBusy}
            onChange={event => setField("visibility", event.target.value as FormVisibility)}>
            {VISIBILITY_OPTIONS.map(option => <option key={option.value} value={option.value}>{t(option.label)}</option>)}
          </select>
        </div>
      </div>
      {hasPublished && <div className="hint">{t("The audience of a published announcement cannot be changed.")}</div>}

      {form.visibility === "department" && (
        <div className={`f${errors.target_org_unit ? " err" : ""}`}>
          <label>{t("Org Unit")} {required}</label>
          <SearchableSelect inputClassName="finput" value={form.target_org_unit} onChange={value => setField("target_org_unit", value)}
            disabled={hasPublished || isBusy} placeholder={t("Select org unit…")} master={{ kind: "orgUnit", list: orgUnitList }}
            options={orgUnits.filter(unit => unit.is_active).map(unit => ({ value: unit.id, label: unit.name }))} />
          <FieldError message={errors.target_org_unit} />
        </div>
      )}

      <div className="g2">
        <div className={`f${errors.category ? " err" : ""}`}>
          <label htmlFor="ann-category">{t("Category")} {required}</label>
          <select id="ann-category" className="finput" value={form.category} disabled={isBusy}
            onChange={event => setField("category", event.target.value as Category)}>
            <option value="">{t("Select category…")}</option>
            {CATEGORIES.map(option => <option key={option.value} value={option.value}>{t(option.label)}</option>)}
          </select>
          <FieldError message={errors.category} />
        </div>
        <div className="f">
          <label htmlFor="ann-priority">{t("Priority")}</label>
          <select id="ann-priority" className="finput" value={form.priority} disabled={isBusy}
            onChange={event => setField("priority", event.target.value as AnnouncementPriority)}>
            {PRIORITIES.map(option => <option key={option.value} value={option.value}>{t(option.label)}</option>)}
          </select>
        </div>
      </div>

      <div className={`f${errors.body ? " err" : ""}`}>
        <label htmlFor="ann-body">{t("Body")} {required}</label>
        <textarea id="ann-body" className="finput" rows={6} style={TEXTAREA_STYLE} value={form.body} placeholder={t("Write your announcement…")}
          onChange={event => setField("body", event.target.value)} disabled={isBusy} />
        <FieldError message={errors.body} />
        <AttachmentFields draft={controller.attachmentDraft} onChange={controller.setAttachmentDraft}
          showLinkErrors={controller.showLinkErrors} uploadProgress={controller.uploadProgress} disabled={isBusy} />
      </div>

      <div className="sechead">{t("PUBLISHING")}</div>
      <div className="g3">
        <div className={`f${errors.publish_date ? " err" : ""}`}>
          <label>{t("Publish date")}</label>
          <DateInput className="finput" value={form.publish_date} onChange={value => setField("publish_date", value)} disabled={hasPublished || isBusy} />
          <FieldError message={errors.publish_date} />
        </div>
        <div className="f">
          <label htmlFor="ann-publish-time">{t("Publish time")}</label>
          <input id="ann-publish-time" type="time" className="finput" value={form.publish_time} disabled={hasPublished || isBusy || !form.publish_date}
            onChange={event => setField("publish_time", event.target.value)} />
        </div>
        <div className={`f${errors.expires_date ? " err" : ""}`}>
          <label>{t("Expiry date")}</label>
          <DateInput className="finput" value={form.expires_date} onChange={value => setField("expires_date", value)} disabled={isBusy} />
          <FieldError message={errors.expires_date} />
        </div>
      </div>
      <div className="hint">
        {hasPublished && editTarget?.published_at
          ? t("Published {date}. Saving changes does not notify anyone again.", { date: formatDateTime(editTarget.published_at) })
          : t("Leave the date blank to publish now; a future date and time schedules it. After the expiry date employees no longer see it.")}
      </div>

      <div style={{ display: "flex", gap: 20, flexWrap: "wrap" }}>
        {check("is_pinned", "Pin this announcement", "ti-pin")}
        {check("notify_in_app", "Send in-app notification", "ti-bell", hasPublished)}
        {canEmail && check("send_email", "Send email notification", "ti-mail", hasPublished)}
      </div>
    </>
  );
}
