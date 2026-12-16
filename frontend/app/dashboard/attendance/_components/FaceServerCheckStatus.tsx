"use client";

// Read-only line on the Face ID upgrades card: the server face check mode that is really in effect, and why when the
// server environment (FACE_SERVER_CROP_CHECK) decides it instead of the app - including a mistyped value (ignored) or a
// value asking for a check that is not released yet (not applied). Payload: services_face_switches.admin_view.
import { useT } from "@/hooks/useI18n";
import type { FaceCaptureSwitchesAdmin, ServerCheckMode } from "@/types/featureSwitches";

const MODE_LABELS: Record<ServerCheckMode, string> = {
  off: "Not running",
  record: "Record only",
  enforce: "Enforced",
};

interface FaceServerCheckStatusProps {
  values: FaceCaptureSwitchesAdmin;
}

export default function FaceServerCheckStatus({ values }: FaceServerCheckStatusProps) {
  const t = useT();
  const noteStyle = { fontSize: 12, color: "var(--warn, #B45309)", display: "block", marginTop: 4 } as const;
  const mode = MODE_LABELS[values.server_check_effective] ?? MODE_LABELS.off;
  return (
    <div style={{ padding: "12px 0", borderBottom: "1px solid var(--outline-v)" }} data-testid="face-server-check-status">
      <div style={{ fontSize: 13.5, fontWeight: 600, color: "var(--on-bg)" }}>{t("Server face check: {mode}", { mode: t(mode) })}</div>
      {values.server_check_overridden_by_server && (
        <span style={noteStyle}>{t("Overridden on the server (FACE_SERVER_CROP_CHECK); the in-app setting is not used.")}</span>
      )}
      {values.server_check_override_invalid && <span style={noteStyle}>{t("Server override value is invalid and is ignored")}</span>}
      {values.server_check_override_locked && (
        <span style={noteStyle}>{t("The server asks for this check, but it is not released yet, so it stays off.")}</span>
      )}
    </div>
  );
}
