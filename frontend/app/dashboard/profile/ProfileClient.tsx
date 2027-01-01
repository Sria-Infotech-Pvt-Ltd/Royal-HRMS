"use client";

// This account's own "My Profile" page (reached via the top-nav avatar
// chip), rebuilt to match the same gated pattern as the ESS "My Profile"
// tab (see app/dashboard/ess/_components/ProfileSummaryTab.tsx): a compact
// "Profile controls" + "at a glance" summary, with the full record shown
// read-only via the shared EmployeeDrawer, and any personal/contact/
// address/emergency-contact change routed through the same profile-
// correction request instead of inline editing. Password, Documents, Face
// ID, and Separation are true self-service actions with no approval
// concept, so those stay as directly-actionable cards below.

import { useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import type { SessionPayload } from "@/lib/session";
import { useFaceRegistrationCard } from "@/hooks/useFaceRegistrationCard";
import Avatar from "@/app/dashboard/employees/_components/Avatar";
import EmployeeDrawer from "@/app/dashboard/employees/_components/EmployeeDrawer";
import ProfileEditModal from "@/app/dashboard/employees/_components/ProfileEditModal";
import ProfileCorrectionModal from "@/app/dashboard/ess/_components/ProfileCorrectionModal";
import ChangePasswordForm from "./ChangePasswordForm";
import FaceRegistrationModal from "@/components/FaceRegistrationModal";
import ProfilePhotoModal from "@/components/ProfilePhotoModal";
import ViewablePhoto from "@/components/photo/ViewablePhoto";
import SeparationCard from "./_components/SeparationCard";
import ProfileDocumentsCard from "./ProfileDocumentsCard";
import ProfileSkillsCard from "./ProfileSkillsCard";
import ProfileFaceIdCard from "./ProfileFaceIdCard";
import { formatDate } from "@/lib/formatDate";
import { useT } from "@/hooks/useI18n";
import type { DocumentTypeConfig } from "@/types/documentTypeConfig";
import {
  type ProfileData, type DocumentItem,
  buildDocEntries, initials, fmtDate, toDrawerEmployee,
} from "./_profileClientData";

export default function ProfileClient({ session }: { session: SessionPayload }) {
  const t = useT();
  // Gates the camera button below and "Edit my details" — an admin-revocable toggle (default granted), so HR can
  // lock down self-service editing for a role without touching the employees.edit permission that governs editing
  // OTHER people's records.
  const canEditOwnProfile = (session.permissions ?? []).includes("employees.edit_own_profile");
  const { data: profile, loading, error: profileError, refetch: refetchProfile } = useFetch<ProfileData>(API.employees.me);
  const { data: docs, refetch: refetchDocs } = useFetch<DocumentItem[]>(API.onboarding.documents);
  const { data: documentTypeConfigData } = useFetch<DocumentTypeConfig[]>(API.onboarding.documentTypeConfig);
  const docEntries = buildDocEntries(docs ?? [], documentTypeConfigData ?? []);
  const [uploadingDocType, setUploadingDocType] = useState<string | null>(null);

  const [showRecord, setShowRecord] = useState(false);
  const [skillsVersion, setSkillsVersion] = useState(0);   // reloads the skills card after a change in the full record
  const [showEdit, setShowEdit] = useState(false);
  const [showCorrection, setShowCorrection] = useState(false);
  const [savedJustNow, setSavedJustNow] = useState(false);
  const [correctionSubmitted, setCorrectionSubmitted] = useState(false);

  const [showFaceRegistration, setShowFaceRegistration] = useState(false);
  const { state: faceCardState, message: faceMessage, canSelfRegister: faceCanSelfRegister, loading: faceCardLoading, notes: faceRejectionNotes, refetch: refetchFaceStatus } = useFaceRegistrationCard();
  const faceTabHidden = !faceCardLoading && faceCardState === "disabled";

  const [showPhotoModal, setShowPhotoModal] = useState(false);
  const [photoOverride,  setPhotoOverride]  = useState<string | null | undefined>(undefined);
  const photoUrl = photoOverride !== undefined ? photoOverride : (profile?.profile_photo_url ?? null);

  async function handleUploadDocument(documentType: string, file: File) {
    if (!profile?.employee_id) return;
    setUploadingDocType(documentType);
    try {
      const formData = new FormData();
      formData.append("document_type", documentType);
      formData.append("file", file);
      await clientApi.post(API.employees.documents(profile.employee_id), formData, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      refetchDocs();
    } finally {
      setUploadingDocType(null);
    }
  }

  const ini        = initials(session.name);
  const joinedDate = fmtDate(profile?.date_of_joining ?? profile?.date_joined);

  return (
    <div>
      <div className="page-header">
        <div>
          <div className="page-title">{t("My Profile")}</div>
          <div className="page-sub">{t("The same employee record and layout used by Admin, with self-service permissions.")}</div>
        </div>
        <div className="page-actions">
          <button className="btn btn-filled" onClick={() => setShowRecord(true)}>{t("Open full employee profile")}</button>
        </div>
      </div>

      {profileError && (
        <div className="alert alert-error mb-16">
          <i className="ti ti-alert-circle" /> {profileError}
        </div>
      )}

      {savedJustNow && (
        <div className="alert alert-success mb-16">
          <i className="ti ti-circle-check" /> {t("Your profile was updated.")}
        </div>
      )}

      {correctionSubmitted && (
        <div className="alert alert-success mb-16">
          <i className="ti ti-circle-check" /> {t("Correction request submitted — track it under My Requests.")}
        </div>
      )}

      {/* ── Avatar + name banner ── */}
      <div className="card mb-16" style={{ padding: "20px 24px", display: "flex", alignItems: "center", gap: 20 }}>
        <div style={{ position: "relative", width: 72, height: 72, flexShrink: 0 }}>
          <ViewablePhoto name={profile?.full_name ?? session.name} photoUrl={photoUrl} onChange={() => setShowPhotoModal(true)}>
            <Avatar text={ini} size={72} photoUrl={photoUrl} />
          </ViewablePhoto>
          {/* Any signed-in user manages their own photo; only editing profile details is permission-gated. */}
          <button
            type="button"
            onClick={() => setShowPhotoModal(true)}
            suppressHydrationWarning
            title={t("Change profile photo")}
            style={{
              position: "absolute", bottom: -2, right: -2,
              width: 26, height: 26, borderRadius: "50%",
              background: "var(--primary)", color: "#fff",
              display: "flex", alignItems: "center", justifyContent: "center",
              border: "2px solid #fff", cursor: "pointer",
            }}
           aria-label={t("Change profile photo")}>
            <i className="ti ti-camera" style={{ fontSize: 12 }} />
          </button>
        </div>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{ fontSize: 20, fontWeight: 700, color: "var(--on-bg)" }}>
            {loading ? "—" : (profile?.full_name ?? session.name)}
          </div>
          <div style={{ fontSize: 13, color: "var(--on-variant)", marginTop: 3 }}>
            {profile?.designation && profile?.department
              ? `${profile.designation} · ${profile.department}`
              : (profile?.designation || profile?.department || "")}
          </div>
          <div style={{ display: "flex", gap: 16, marginTop: 8, flexWrap: "wrap" }}>
            {profile?.employee_id && (
              <span style={{ fontSize: 11, background: "color-mix(in srgb, var(--brand) 10%, transparent)", color: "var(--primary)", padding: "2px 10px", borderRadius: 20, fontWeight: 600 }}>
                {profile.employee_id}
              </span>
            )}
            {profile?.branch && (
              <span style={{ fontSize: 12, color: "var(--on-variant)", display: "flex", alignItems: "center", gap: 4 }}>
                <i className="ti ti-building" style={{ fontSize: 12 }} />{profile.branch}
              </span>
            )}
            {joinedDate !== "—" && (
              <span style={{ fontSize: 12, color: "var(--on-variant)", display: "flex", alignItems: "center", gap: 4 }}>
                <i className="ti ti-calendar" style={{ fontSize: 12 }} />{t("Joined {date}", { date: joinedDate })}
              </span>
            )}
          </div>
        </div>
      </div>

      {/* ── Profile controls ── */}
      <div className="card mb-16">
        <div style={{ padding: "18px 20px 4px" }}>
          <div style={{ fontWeight: 700, fontSize: 15 }}>{t("Profile controls")}</div>
          <div style={{ fontSize: 12.5, color: "var(--on-variant)", marginTop: 2 }}>{t("Review your official record or request an approved correction.")}</div>
        </div>
        <div style={{ padding: "12px 20px 20px", display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
          <button
            type="button"
            onClick={() => setShowRecord(true)}
            style={{ textAlign: "left", background: "var(--surface)", border: "1px solid var(--outline-v)", borderRadius: "var(--radius)", padding: "14px 16px", cursor: "pointer" }}
          >
            <div style={{ fontWeight: 600, fontSize: 13.5, color: "var(--on-bg)" }}>{t("View employee record")}</div>
            <div style={{ fontSize: 12, color: "var(--on-variant)", marginTop: 3 }}>{t("Personal, employment, pay, statutory, leave and audit details")}</div>
          </button>
          {canEditOwnProfile ? (
            <button
              type="button"
              onClick={() => setShowEdit(true)}
              style={{ textAlign: "left", background: "var(--surface)", border: "1px solid var(--outline-v)", borderRadius: "var(--radius)", padding: "14px 16px", cursor: "pointer" }}
            >
              <div style={{ fontWeight: 600, fontSize: 13.5, color: "var(--on-bg)" }}>{t("Edit my details")}</div>
              <div style={{ fontSize: 12, color: "var(--on-variant)", marginTop: 3 }}>{t("Update your mobile number, address or emergency contact")}</div>
            </button>
          ) : (
            <button
              type="button"
              onClick={() => setShowCorrection(true)}
              style={{ textAlign: "left", background: "var(--surface)", border: "1px solid var(--outline-v)", borderRadius: "var(--radius)", padding: "14px 16px", cursor: "pointer" }}
            >
              <div style={{ fontWeight: 600, fontSize: 13.5, color: "var(--on-bg)" }}>{t("Request profile correction")}</div>
              <div style={{ fontSize: 12, color: "var(--on-variant)", marginTop: 3 }}>{t("Submit a change for HR to review and apply")}</div>
            </button>
          )}
        </div>
      </div>

      {/* ── My record at a glance ── */}
      <div className="card mb-16">
        <div style={{ padding: "18px 20px 4px" }}>
          <div style={{ fontWeight: 700, fontSize: 15 }}>{t("My record at a glance")}</div>
          <div style={{ fontSize: 12.5, color: "var(--on-variant)", marginTop: 2 }}>{t("Review official fields, then open the full record for all sections.")}</div>
        </div>
        <div style={{ padding: "4px 20px 20px", display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(200px, 280px))", gap: 14 }}>
          <div style={{ background: "var(--bg-mid)", borderRadius: "var(--radius)", padding: "12px 16px" }}>
            <div style={{ fontSize: 11, fontWeight: 700, color: "var(--on-variant)", letterSpacing: "0.04em" }}>{t("EMPLOYEE ID")}</div>
            <div style={{ fontSize: 14, fontWeight: 600, color: "var(--on-bg)", marginTop: 4 }}>{profile?.employee_id ?? "—"}</div>
          </div>
          <div style={{ background: "var(--bg-mid)", borderRadius: "var(--radius)", padding: "12px 16px" }}>
            <div style={{ fontSize: 11, fontWeight: 700, color: "var(--on-variant)", letterSpacing: "0.04em" }}>{t("DATE OF BIRTH")}</div>
            <div style={{ fontSize: 14, fontWeight: 600, color: "var(--on-bg)", marginTop: 4 }}>{profile?.profile?.date_of_birth ? formatDate(profile.profile.date_of_birth) : "—"}</div>
          </div>
          <div style={{ background: "var(--bg-mid)", borderRadius: "var(--radius)", padding: "12px 16px" }}>
            <div style={{ fontSize: 11, fontWeight: 700, color: "var(--on-variant)", letterSpacing: "0.04em" }}>{t("DATE OF JOINING")}</div>
            <div style={{ fontSize: 14, fontWeight: 600, color: "var(--on-bg)", marginTop: 4 }}>{joinedDate}</div>
          </div>
          <div style={{ background: "var(--bg-mid)", borderRadius: "var(--radius)", padding: "12px 16px" }}>
            <div style={{ fontSize: 11, fontWeight: 700, color: "var(--on-variant)", letterSpacing: "0.04em" }}>{t("WORK LOCATION")}</div>
            <div style={{ fontSize: 14, fontWeight: 600, color: "var(--on-bg)", marginTop: 4 }}>{profile?.work_location || "—"}</div>
          </div>
        </div>
      </div>

      {/* ── Documents — true self-service, no approval needed ── */}
      <ProfileDocumentsCard
        docEntries={docEntries}
        uploadingDocType={uploadingDocType}
        onUploadDocument={handleUploadDocument}
      />

      {/* ── Skills & Certificates — added one by one, true self-service ── */}
      <ProfileSkillsCard key={skillsVersion} jobTitle={profile?.designation ?? ""} />

      {/* ── Face ID — true self-service, no approval needed ── */}
      {!faceTabHidden && (
        <ProfileFaceIdCard
          faceCardState={faceCardState}
          message={faceMessage}
          canSelfRegister={faceCanSelfRegister}
          faceRejectionNotes={faceRejectionNotes}
          onRegister={() => setShowFaceRegistration(true)}
        />
      )}

      {/* ── Security — true self-service, no approval needed ── */}
      <div className="card mb-16">
        <div className="card-header">
          <span className="card-title"><i className="ti ti-lock" />{t("Change Password")}</span>
        </div>
        <div className="card-body" style={{ maxWidth: 500 }}>
          <ChangePasswordForm />
        </div>
      </div>

      <SeparationCard />

      {showRecord && profile && (
        <EmployeeDrawer
          employee={toDrawerEmployee(profile, photoUrl)}
          mode="self"
          onClose={() => setShowRecord(false)}
          onChanged={() => setSkillsVersion(version => version + 1)}
          onRequestCorrection={() => {
            setShowRecord(false);
            // Self-editing is only offered when the account actually holds
            // employees.edit_own_profile — otherwise this must go through
            // the real HR-approved request flow (ProfileCorrectionModal),
            // never a silent bypass straight to the editable form.
            if (canEditOwnProfile) setShowEdit(true);
            else setShowCorrection(true);
          }}
          correctionLabel={canEditOwnProfile ? t("Edit my details") : t("Request profile correction")}
        />
      )}

      {showCorrection && (
        <ProfileCorrectionModal
          onClose={() => setShowCorrection(false)}
          onSubmitted={() => { setShowCorrection(false); setCorrectionSubmitted(true); }}
        />
      )}

      {showEdit && profile && (
        <ProfileEditModal
          profile={profile}
          onClose={() => setShowEdit(false)}
          onSaved={() => { setShowEdit(false); setSavedJustNow(true); refetchProfile(); }}
        />
      )}

      {showFaceRegistration && (
        <FaceRegistrationModal
          mode={faceCardState === "not_registered" ? "register" : "update"}
          onClose={() => { setShowFaceRegistration(false); refetchFaceStatus(); }}
        />
      )}

      {showPhotoModal && (
        <ProfilePhotoModal
          hasExistingPhoto={Boolean(photoUrl)}
          onClose={() => setShowPhotoModal(false)}
          onUploaded={url => { setPhotoOverride(url); setShowPhotoModal(false); }}
          onRemoved={() => { setPhotoOverride(null); setShowPhotoModal(false); }}
        />
      )}
    </div>
  );
}
