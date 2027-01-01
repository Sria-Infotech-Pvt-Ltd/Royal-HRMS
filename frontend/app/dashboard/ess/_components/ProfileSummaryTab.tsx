"use client";

// Landing view for the ESS "My Profile" tab. "Open full employee profile"
// opens the exact same read-only Employee Drawer Admin sees from the
// Employee Directory (self-service mode: no edit/reveal-sensitive controls)
// — matching this page's own subtitle ("The same employee record and
// layout used by Admin"). Employees save their own government IDs and bank
// details in that record (IdsAndBankSection); all other corrections go through
// the HR-approved request flow (ProfileCorrectionModal), even for accounts
// holding employees.edit_own_profile.

import { tr } from "@/lib/i18n/tr";
import { isFutureDate } from "@/lib/employeeLifecycle";
import { useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { useMyApprovals } from "@/hooks/useMyApprovals";
import type { ApprovalChain } from "@/types/approvers";
import { API } from "@/lib/api/endpoints";
import { formatDate } from "@/lib/formatDate";
import EmployeeDrawer from "@/app/dashboard/employees/_components/EmployeeDrawer";
import ProfileCorrectionModal from "./ProfileCorrectionModal";
import Avatar from "@/app/dashboard/employees/_components/Avatar";
import ProfilePhotoModal from "@/components/ProfilePhotoModal";
import ViewablePhoto from "@/components/photo/ViewablePhoto";
import { initials } from "@/app/dashboard/employees/_data";
import type { Employee } from "@/app/dashboard/employees/_data";

interface ProfileSummaryData {
  employee_id:      string;
  full_name:        string;
  email:            string;
  phone:            string | null;
  designation:      string;
  department:       string;
  branch:           string;
  profile_photo_url?: string | null;
  date_of_joining:  string | null;
  date_joined:      string | null;
  work_location:    string | null;
  employment_status_display: string | null;
  status:           string | null;
  employment_status?: string | null;
  onboarding_status?: string | null;
  reporting_manager?: { name: string | null } | null;
  profile:          {
    date_of_birth: string | null;
    current_address?: string | null;
    current_address_line2?: string | null;
    current_village?: string | null;
    current_district?: string | null;
    current_state?: string | null;
    current_pin_code?: string | null;
    permanent_address?: string | null;
    permanent_address_line2?: string | null;
    permanent_village?: string | null;
    permanent_district?: string | null;
    permanent_state?: string | null;
    permanent_pin_code?: string | null;
    permanent_same_as_current?: boolean;
    emergency_name?: string | null;
    emergency_relationship?: string | null;
    emergency_phone?: string | null;
    emergency_email?: string | null;
  } | null;
}

function fmtDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (isNaN(d.getTime())) return iso;
  return formatDate(d);
}

function toDrawerEmployee(d: ProfileSummaryData, photoUrl?: string | null): Employee {
  const [firstName, ...rest] = (d.full_name || "").split(" ");
  return {
    id: d.employee_id, code: d.employee_id,
    firstName: firstName || "", middleName: "", lastName: rest.join(" "),
    email: d.email, phone: d.phone ?? "",
    department: d.department, designation: d.designation,
    dateOfJoining: d.date_of_joining ?? d.date_joined ?? "", dateOfBirth: "",
    location: d.branch, gender: "male",
    status: d.onboarding_status === "pending" ? "onboarding" : "active",
    needsOnboardingData: d.onboarding_status !== "complete",
    employmentStatus: d.employment_status ?? "confirmed", confirmationDate: null,
    details: {}, tables: {},
    photoUrl: photoUrl ?? d.profile_photo_url ?? undefined,
  };
}

/** What this stage is called (L1 is HR and L2 the department head by default; the approval rule decides). */
function approverTitle(chain: ApprovalChain | null | undefined, stage: "l1" | "l2", fallback: string): string {
  const label = chain?.stages.find(entry => entry.stage === stage)?.label;
  return (label ? tr(label) : fallback).toUpperCase();
}

/** Name of the person who will approve at this stage, as resolved by the server (the same chain leave requests use). */
function approverName(chain: ApprovalChain | null | undefined, stage: "l1" | "l2"): string {
  const item = chain?.stages.find(entry => entry.stage === stage);
  if (!item) return "—";
  if (item.status === "skipped") return tr("Not applicable");
  return item.user?.full_name || tr("Not assigned");
}

export default function ProfileSummaryTab() {
  const { data } = useFetch<ProfileSummaryData>(API.employees.me);
  const { chain } = useMyApprovals();
  const [showRecord, setShowRecord] = useState(false);
  const [showCorrection, setShowCorrection] = useState(false);
  const [correctionSubmitted, setCorrectionSubmitted] = useState(false);
  const [showPhotoModal, setShowPhotoModal] = useState(false);
  const [photoOverride, setPhotoOverride] = useState<string | null | undefined>(undefined);
  const photoUrl = photoOverride !== undefined ? photoOverride : (data?.profile_photo_url ?? null);
  const [firstName, ...restName] = (data?.full_name ?? "").split(" ");

  return (
    <div>
      <div className="page-header">
        <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
          <div style={{ position: "relative", width: 48, height: 48, flexShrink: 0 }}>
            <ViewablePhoto name={data?.full_name ?? ""} photoUrl={photoUrl} onChange={() => setShowPhotoModal(true)}>
              <Avatar text={initials(firstName || "", restName.join(" "))} size={48} photoUrl={photoUrl} />
            </ViewablePhoto>
            {/* Any signed-in user manages their own photo; only editing profile details is permission-gated. */}
            <button
              type="button"
              onClick={() => setShowPhotoModal(true)}
              suppressHydrationWarning
              title={tr("Change profile photo")}
              style={{
                position: "absolute", bottom: -2, right: -2,
                width: 20, height: 20, borderRadius: "50%",
                background: "var(--primary)", color: "#fff",
                display: "flex", alignItems: "center", justifyContent: "center",
                border: "2px solid var(--surface)", cursor: "pointer",
              }}
             aria-label={tr("Change profile photo")}>
              <i className="ti ti-camera" style={{ fontSize: 10 }} />
            </button>
          </div>
          <div>
            <div className="page-title">{tr("My profile")}</div>
            <div className="page-sub">{tr("The same employee record and layout used by Admin, with self-service permissions.")}</div>
          </div>
        </div>
        <div className="page-actions">
          <button className="btn btn-filled" onClick={() => setShowRecord(true)}>{tr("Open full employee profile")}</button>
        </div>
      </div>

      {showPhotoModal && (
        <ProfilePhotoModal
          hasExistingPhoto={Boolean(photoUrl)}
          onClose={() => setShowPhotoModal(false)}
          onUploaded={url => { setPhotoOverride(url); setShowPhotoModal(false); }}
          onRemoved={() => { setPhotoOverride(null); setShowPhotoModal(false); }}
        />
      )}

      {correctionSubmitted && (
        <div className="alert alert-success mb-16">
          <i className="ti ti-circle-check" /> {tr("Correction request submitted — track it under My Requests.")}
        </div>
      )}

      <div className="card mb-16">
        <div style={{ padding: "18px 20px 4px" }}>
          <div style={{ fontWeight: 700, fontSize: 15 }}>{tr("Profile controls")}</div>
          <div style={{ fontSize: 12.5, color: "var(--on-variant)", marginTop: 2 }}>{tr("Review your official record or update your contact details.")}</div>
        </div>
        <div className="ess-pair" style={{ padding: "12px 20px 20px", gap: 10 }}>
          <button
            type="button"
            onClick={() => setShowRecord(true)}
            style={{ textAlign: "left", background: "var(--surface)", border: "1px solid var(--outline-v)", borderRadius: "var(--radius)", padding: "14px 16px", cursor: "pointer" }}
          >
            <div style={{ fontWeight: 600, fontSize: 13.5, color: "var(--on-bg)" }}>{tr("View employee record")}</div>
            <div style={{ fontSize: 12, color: "var(--on-variant)", marginTop: 3 }}>{tr("Personal, employment, pay, statutory, leave and audit details")}</div>
          </button>
          <button
            type="button"
            onClick={() => setShowCorrection(true)}
            style={{ textAlign: "left", background: "var(--surface)", border: "1px solid var(--outline-v)", borderRadius: "var(--radius)", padding: "14px 16px", cursor: "pointer" }}
          >
            <div style={{ fontWeight: 600, fontSize: 13.5, color: "var(--on-bg)" }}>{tr("Request profile correction")}</div>
            <div style={{ fontSize: 12, color: "var(--on-variant)", marginTop: 3 }}>{tr("Submit a change for HR to review and apply")}</div>
          </button>
        </div>
      </div>

      <div className="card">
        <div style={{ padding: "18px 20px 4px" }}>
          <div style={{ fontWeight: 700, fontSize: 15 }}>{tr("My record at a glance")}</div>
          <div style={{ fontSize: 12.5, color: "var(--on-variant)", marginTop: 2 }}>{tr("Review official fields, then open the full record for all sections.")}</div>
        </div>
        <div style={{ padding: "4px 20px 20px", display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(max(200px, calc((100% - 42px) / 4)), 1fr))", gap: 14 }}>
          <div style={{ background: "var(--bg-mid)", borderRadius: "var(--radius)", padding: "12px 16px" }}>
            <div style={{ fontSize: 11, fontWeight: 700, color: "var(--on-variant)", letterSpacing: "0.04em" }}>{tr("EMPLOYEE ID")}</div>
            <div style={{ fontSize: 14, fontWeight: 600, color: "var(--on-bg)", marginTop: 4 }}>{data?.employee_id ?? "—"}</div>
          </div>
          <div style={{ background: "var(--bg-mid)", borderRadius: "var(--radius)", padding: "12px 16px" }}>
            <div style={{ fontSize: 11, fontWeight: 700, color: "var(--on-variant)", letterSpacing: "0.04em" }}>{tr("DATE OF BIRTH")}</div>
            <div style={{ fontSize: 14, fontWeight: 600, color: "var(--on-bg)", marginTop: 4 }}>{fmtDate(data?.profile?.date_of_birth)}</div>
          </div>
          <div style={{ background: "var(--bg-mid)", borderRadius: "var(--radius)", padding: "12px 16px" }}>
            <div style={{ fontSize: 11, fontWeight: 700, color: "var(--on-variant)", letterSpacing: "0.04em" }}>{tr("DATE OF JOINING")}</div>
            <div style={{ fontSize: 14, fontWeight: 600, color: "var(--on-bg)", marginTop: 4 }}>{fmtDate(data?.date_of_joining ?? data?.date_joined)}</div>
            {isFutureDate(data?.date_of_joining) && (
              <div style={{ fontSize: 11, color: "var(--info)", marginTop: 4 }}>
                {tr("Attendance, leave and expenses open from your joining date. You can complete onboarding now.")}
              </div>
            )}
          </div>
          <div style={{ background: "var(--bg-mid)", borderRadius: "var(--radius)", padding: "12px 16px" }}>
            <div style={{ fontSize: 11, fontWeight: 700, color: "var(--on-variant)", letterSpacing: "0.04em" }}>{tr("WORK LOCATION")}</div>
            <div style={{ fontSize: 14, fontWeight: 600, color: "var(--on-bg)", marginTop: 4 }}>{data?.work_location || data?.branch || "—"}</div>
          </div>
          <div style={{ background: "var(--bg-mid)", borderRadius: "var(--radius)", padding: "12px 16px" }}>
            <div style={{ fontSize: 11, fontWeight: 700, color: "var(--on-variant)", letterSpacing: "0.04em" }}>{tr("MOBILE NUMBER")}</div>
            <div style={{ fontSize: 14, fontWeight: 600, color: "var(--on-bg)", marginTop: 4 }}>{data?.phone || "—"}</div>
          </div>
          <div style={{ background: "var(--bg-mid)", borderRadius: "var(--radius)", padding: "12px 16px" }}>
            <div style={{ fontSize: 11, fontWeight: 700, color: "var(--on-variant)", letterSpacing: "0.04em" }}>{tr("WORK EMAIL")}</div>
            <div style={{ fontSize: 14, fontWeight: 600, color: "var(--on-bg)", marginTop: 4, wordBreak: "break-all" }}>{data?.email || "—"}</div>
          </div>
          <div style={{ background: "var(--bg-mid)", borderRadius: "var(--radius)", padding: "12px 16px" }}>
            <div style={{ fontSize: 11, fontWeight: 700, color: "var(--on-variant)", letterSpacing: "0.04em" }}>{approverTitle(chain, "l1", tr("L1 approver"))}</div>
            <div style={{ fontSize: 14, fontWeight: 600, color: "var(--on-bg)", marginTop: 4 }}>{approverName(chain, "l1")}</div>
          </div>
          <div style={{ background: "var(--bg-mid)", borderRadius: "var(--radius)", padding: "12px 16px" }}>
            <div style={{ fontSize: 11, fontWeight: 700, color: "var(--on-variant)", letterSpacing: "0.04em" }}>{approverTitle(chain, "l2", tr("L2 approver"))}</div>
            <div style={{ fontSize: 14, fontWeight: 600, color: "var(--on-bg)", marginTop: 4 }}>{approverName(chain, "l2")}</div>
          </div>
        </div>
      </div>

      {showRecord && data && (
        <EmployeeDrawer
          employee={toDrawerEmployee(data, photoUrl)}
          mode="self"
          onClose={() => setShowRecord(false)}
          onRequestCorrection={() => {
            setShowRecord(false);
            setShowCorrection(true);
          }}
          correctionLabel={tr("Request profile correction")}
        />
      )}

      {showCorrection && (
        <ProfileCorrectionModal
          onClose={() => setShowCorrection(false)}
          onSubmitted={() => { setShowCorrection(false); setCorrectionSubmitted(true); }}
        />
      )}

    </div>
  );
}
