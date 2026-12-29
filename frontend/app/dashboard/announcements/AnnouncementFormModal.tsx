"use client";

// The create/edit announcement dialog. Buttons: Cancel, Save Draft and Publish (labelled Schedule when the publish time is in the
// future). An announcement that has already gone out offers only Save Changes: editing it never notifies anyone again.

import RefModal from "@/components/employees/RefModal";
import { useT } from "@/hooks/useI18n";
import type { MasterListState } from "@/components/masterData/MasterDataHint";
import type { AnnouncementFormController } from "@/hooks/useAnnouncementForm";
import type { Branch } from "@/types/announcement";
import type { OrgUnit } from "@/types/orgStructure";
import AnnouncementFormFields from "./AnnouncementFormFields";

interface Props {
  controller: AnnouncementFormController;
  orgUnits:   OrgUnit[];
  branches:   Branch[];
  orgUnitList: MasterListState;
  branchList:  MasterListState;
  isOrgWide:  boolean;
  canEmail:   boolean;
}

const SPINNER = <i className="ti ti-loader-2" style={{ animation: "spin 1s linear infinite" }} aria-hidden="true" />;

export default function AnnouncementFormModal({ controller, orgUnits, branches, orgUnitList, branchList, isOrgWide, canEmail }: Props) {
  const t = useT();
  const { submitting, hasPublished, willSchedule, editTarget } = controller;
  const isBusy = submitting !== null;
  if (!controller.isOpen) return null;

  const publishLabel = willSchedule ? t("Schedule") : t("Publish");
  const actions = (
    <>
      <button type="button" className="rvbtn" onClick={controller.close} disabled={isBusy}>{t("Cancel")}</button>
      {hasPublished ? (
        <button type="button" className="rvbtn pri" onClick={() => controller.submit("save")} disabled={isBusy}>
          {submitting === "save" ? <>{SPINNER} {t("Saving…")}</> : <><i className="ti ti-device-floppy" aria-hidden="true" /> {t("Save Changes")}</>}
        </button>
      ) : (
        <>
          <button type="button" className="rvbtn" onClick={() => controller.submit("draft")} disabled={isBusy}>
            {submitting === "draft" ? <>{SPINNER} {t("Saving…")}</> : <><i className="ti ti-file-pencil" aria-hidden="true" /> {t("Save Draft")}</>}
          </button>
          <button type="button" className="rvbtn pri" onClick={() => controller.submit("publish")} disabled={isBusy}>
            {submitting === "publish"
              ? <>{SPINNER} {willSchedule ? t("Scheduling…") : t("Publishing…")}</>
              : <><i className={`ti ${willSchedule ? "ti-calendar-time" : "ti-send"}`} aria-hidden="true" /> {publishLabel}</>}
          </button>
        </>
      )}
    </>
  );

  return (
    <RefModal
      title={editTarget ? t("Edit") : t("Create")}
      accent={t("announcement")}
      subtitle={hasPublished
        ? t("Correct the text, category, priority, pin or expiry. People who already received it are not notified again.")
        : t("Save it as a draft, publish it now, or pick a future date and time to schedule it.")}
      onClose={controller.close}
      closeDisabled={isBusy}
      note={willSchedule ? <span><i className="ti ti-calendar-time" aria-hidden="true" /> {t("Will be published automatically at the chosen time.")}</span> : null}
      actions={actions}
    >
      <AnnouncementFormFields controller={controller} orgUnits={orgUnits} branches={branches} orgUnitList={orgUnitList} branchList={branchList} isOrgWide={isOrgWide} canEmail={canEmail} />
    </RefModal>
  );
}
