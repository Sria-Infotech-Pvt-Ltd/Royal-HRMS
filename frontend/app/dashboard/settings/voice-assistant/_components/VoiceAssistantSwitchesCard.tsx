"use client";

// Settings -> Voice assistant: the in-app switches for the AI voice assistant and live speech (backend
// apps/voice_commands/assistant_switches.py). Changes are a draft until "Save" (then they apply within about a minute
// and are written to the audit log); "Discard Changes" drops them. settings.view shows the card read-only; settings.edit
// can change it. Neither switch is a safeguard, so turning one off never asks for a reason (lib/adminSwitchReasonRules.ts);
// the reason field is wired anyway so a future safeguard switch only needs its rule.
import { useRouter } from "next/navigation";
import { useAdminSwitches } from "@/hooks/useAdminSwitches";
import { useT } from "@/hooks/useI18n";
import SwitchSettingRow from "@/components/SwitchSettingRow";
import SwitchChangeReasonField from "@/components/SwitchChangeReasonField";
import { API } from "@/lib/api/endpoints";
import type { VoiceAssistantMode, VoiceSwitchesAdmin } from "@/types/featureSwitches";

const MODE_LABELS: Record<VoiceAssistantMode, string> = {
  off: "Off - voice works exactly as today",
  shadow: "Shadow - the AI only practises in the background; nobody sees a difference",
  on: "On - for the positions given the \"voice.assistant_tools\" permission",
};

export default function VoiceAssistantSwitchesCard() {
  const t = useT();
  const router = useRouter();
  const { draft: values, loading, error, canEdit, isDirty, isSaving, change, discard, save, needsReason, reason, setReason } =
    useAdminSwitches<VoiceSwitchesAdmin>(API.voice.switchesAdmin);
  const isBusy = isSaving;

  return (
    <div className="card">
      <div className="card-header">
        <div className="card-title"><i className="ti ti-microphone" /> {t("Voice assistant")}</div>
      </div>
      <div className="card-body">
        {loading && !values && <p style={{ fontSize: 13, color: "var(--on-variant)" }}>{t("Loading…")}</p>}
        {error && !values && <p role="alert" style={{ fontSize: 13, color: "var(--error)" }}>{t("Could not load the voice assistant switches.")}</p>}
        {values && (
          <>
            <div style={{ padding: "12px 0", borderBottom: "1px solid var(--outline-v)" }}>
              <label className="field-label" htmlFor="voice-assistant-mode">{t("AI assistant")}</label>
              <select
                id="voice-assistant-mode" className="field-input field-select" value={values.assistant_mode}
                disabled={!canEdit || isBusy || values.assistant_mode_overridden_by_server}
                // The options are exactly the VoiceAssistantMode values (MODE_LABELS keys).
                onChange={event => change({ assistant_mode: event.target.value as VoiceAssistantMode })}
              >
                {(Object.keys(MODE_LABELS) as VoiceAssistantMode[]).map(mode => <option key={mode} value={mode}>{t(MODE_LABELS[mode])}</option>)}
              </select>
              <span style={{ fontSize: 12, color: "var(--on-variant)", display: "block", marginTop: 4 }}>
                {t("Handles requests with several steps and asks the person to Confirm or Cancel before any change. Uses paid Sarvam AI calls (Shadow is capped per day).")}
              </span>
              <span style={{ fontSize: 12, color: "var(--on-variant)", display: "block", marginTop: 4 }}>
                {t("Positions with the permission: {count}.", { count: values.assistant_seats })}{" "}
                <button type="button" className="btn btn-ghost" style={{ height: 24, fontSize: 12, padding: "0 8px" }}
                  onClick={() => router.push("/dashboard/settings/access")}>{t("Manage in Permissions")}</button>
              </span>
              {values.assistant_mode === "on" && values.assistant_seats === 0 && !values.assistant_mode_overridden_by_server && (
                <span style={{ fontSize: 12, color: "var(--warn, #B45309)", display: "block", marginTop: 4 }}>
                  {t("No position has the permission yet, so nobody gets the assistant.")}
                </span>
              )}
              {values.assistant_mode_overridden_by_server && (
                <span style={{ fontSize: 12, color: "var(--warn, #B45309)", display: "block", marginTop: 4 }}>
                  {t("Set by the server configuration (VOICE_TOOL_PLANNER): in effect now: {mode}.", { mode: t(MODE_LABELS[values.assistant_mode_effective]) })}
                </span>
              )}
            </div>
            <SwitchSettingRow
              label={t("Live speech")}
              description={t("Words appear while the person speaks and spoken replies start sooner. Falls back to the current way automatically if the live connection fails.")}
              checked={values.streaming_overridden_by_server ? values.streaming_effective : values.streaming}
              disabled={!canEdit || isBusy || values.streaming_overridden_by_server}
              note={values.streaming_overridden_by_server ? t("Set by the server configuration (VOICE_STREAMING_ENABLED).") : undefined}
              onChange={next => change({ streaming: next })}
            />
            {canEdit && needsReason && (
              <SwitchChangeReasonField id="voice-switches-reason" value={reason} onChange={setReason} disabled={isBusy} />
            )}
            {!canEdit && <p style={{ fontSize: 12, color: "var(--on-variant)", margin: "8px 0 0" }}>{t("You can view these switches but not change them.")}</p>}
            {canEdit && (
              <div style={{ display: "flex", justifyContent: "flex-end", gap: 8, paddingTop: 16 }}>
                <button type="button" className="btn btn-ghost" onClick={discard} disabled={!isDirty || isBusy}>{t("Discard Changes")}</button>
                <button type="button" className="btn btn-filled" onClick={() => void save()} disabled={!isDirty || isBusy}>
                  {isSaving ? t("Saving…") : <><i className="ti ti-device-floppy" /> {t("Save")}</>}
                </button>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}
