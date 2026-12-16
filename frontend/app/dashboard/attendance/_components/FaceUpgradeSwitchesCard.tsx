"use client";

// Settings -> Attendance Rules -> "Face ID upgrades": the in-app on/off switches for the distance improvements (backend
// services_face_switches.py). The server face check is not offered here, only shown (the mode in effect, and a note when
// the server environment decides it). A switch forced by a NEXT_PUBLIC_FACE_* build variable (lib/faceApi/distanceConfig)
// shows its fixed value, read-only. Turning a switch off asks for a written reason before Save (useAdminSwitches).
// Flipping a switch only changes the draft; the page's Save All sends it (it then reaches punches within about a minute
// and is written to the audit log), Discard Changes drops it. settings.view shows the card read-only; settings.edit can
// change it. The page owns the switches (useAdminSwitches).
import type { AdminSwitches } from "@/hooks/useAdminSwitches";
import { useT } from "@/hooks/useI18n";
import SwitchSettingRow from "@/components/SwitchSettingRow";
import SwitchChangeReasonField from "@/components/SwitchChangeReasonField";
import FaceServerCheckStatus from "./FaceServerCheckStatus";
import type { FaceCaptureSwitchesAdmin, FaceDistanceSwitch } from "@/types/featureSwitches";

const DISTANCE_SWITCHES: { field: FaceDistanceSwitch; label: string; description: string }[] = [
  { field: "hd_camera", label: "HD camera",
    description: "Ask the camera for 1280×720 instead of 640×480, so a face further away still has enough detail." },
  { field: "roi_detect", label: "Full-detail check for distant faces",
    description: "Look at the face again on a full-resolution cut-out around it, so a small, distant face is still found. Works together with HD camera: on a normal camera it changes nothing." },
  { field: "pixel_gate", label: "Eye-distance rule",
    description: "Decide \"too far\" by the pixels between the eyes instead of how much of the frame the face fills. With HD camera on, people can stand further back; on a normal camera the limit stays about the same." },
  { field: "auto_zoom", label: "Auto-zoom preview",
    description: "When the person stands back, the camera preview zooms in so the face fills the oval. At normal distance there is little or no zoom. Display only." },
];

/** The build-time value forcing a switch ("1" = on, anything else = off), or undefined when the app decides. Literal
 *  process.env references so Next inlines them - the same variables distanceConfig.ts reads. */
export function faceBuildOverride(field: FaceDistanceSwitch): boolean | undefined {
  const raw = {
    hd_camera: process.env.NEXT_PUBLIC_FACE_HD_CAMERA,
    roi_detect: process.env.NEXT_PUBLIC_FACE_ROI_DETECT,
    pixel_gate: process.env.NEXT_PUBLIC_FACE_PIXEL_GATE,
    auto_zoom: process.env.NEXT_PUBLIC_FACE_AUTO_ZOOM,
  }[field];
  return raw === undefined || raw === "" ? undefined : raw === "1";
}

interface FaceUpgradeSwitchesCardProps {
  switches: AdminSwitches<FaceCaptureSwitchesAdmin>;
}

export default function FaceUpgradeSwitchesCard({ switches }: FaceUpgradeSwitchesCardProps) {
  const t = useT();
  const { draft: values, loading, error, canEdit, isSaving, change, needsReason, reason, setReason } = switches;

  return (
    <div className="card">
      <div className="card-header">
        <div className="card-title"><i className="ti ti-adjustments" /> {t("Face ID upgrades")}</div>
      </div>
      <div className="card-body">
        {loading && !values && <p style={{ fontSize: 13, color: "var(--on-variant)" }}>{t("Loading…")}</p>}
        {error && !values && <p role="alert" style={{ fontSize: 13, color: "var(--error)" }}>{t("Could not load the Face ID upgrade switches.")}</p>}
        {values && (
          <>
            {DISTANCE_SWITCHES.map(item => {
              const forced = faceBuildOverride(item.field);
              return (
                <SwitchSettingRow
                  key={item.field} label={t(item.label)} description={t(item.description)}
                  checked={forced ?? values[item.field]} disabled={!canEdit || isSaving || forced !== undefined}
                  note={forced === undefined ? undefined : t(forced ? "Fixed by the app build: always on." : "Fixed by the app build: always off.")}
                  onChange={next => change({ [item.field]: next })}
                />
              );
            })}
            <FaceServerCheckStatus values={values} />
            {canEdit && needsReason && (
              <SwitchChangeReasonField id="face-switches-reason" value={reason} onChange={setReason} disabled={isSaving} />
            )}
            {!canEdit && <p style={{ fontSize: 12, color: "var(--on-variant)", margin: 0 }}>{t("You can view these switches but not change them.")}</p>}
          </>
        )}
      </div>
    </div>
  );
}
