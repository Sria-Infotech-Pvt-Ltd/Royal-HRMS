"use client";

// Settings -> Smart Geo -> Live mode. Shadow mode only records and compares; live mode turns a verified arrival or departure into a real
// official punch. Everything starts off. The switch, the stop button and each person's mode are for an all-branches Smart Geo manager;
// the server checks that on every call. Nothing here changes the face policy or consent.
import { useState } from "react";
import Modal from "@/components/Modal";
import SwitchSettingRow from "@/components/SwitchSettingRow";
import { useT } from "@/hooks/useI18n";
import { useSmartGeoLive } from "@/hooks/useSmartGeoLive";
import LivePilotCard from "./LivePilotCard";
import LiveReviewLists from "./LiveReviewLists";
import ReasonModal from "./ReasonModal";

const REFUSED = 403;

function StateLine({ ok, text }: { ok: boolean; text: string }) {
  return (
    <li style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 13 }}>
      <i className={`ti ${ok ? "ti-circle-check" : "ti-circle-x"}`} aria-hidden="true" style={{ color: ok ? "#2e9d55" : "var(--error)" }} />
      <span>{text}</span>
    </li>
  );
}

export default function LiveModeScreen() {
  const t = useT();
  const [refreshKey, setRefreshKey] = useState(0);
  const live = useSmartGeoLive(() => setRefreshKey(key => key + 1));
  const [dialog, setDialog] = useState<"turnOn" | "stop" | null>(null);
  const [hasAgreed, setHasAgreed] = useState(false);
  const { settings } = live;

  if (live.status === REFUSED) {
    return <div className="alert alert-warn" role="alert"><i className="ti ti-lock" /><span>{t("You do not have access to Smart Geo. Ask an administrator to give your position the Smart Geo manager permission.")}</span></div>;
  }
  const canTurnOn = Boolean(settings?.featureEnabled && settings.faceCoversAuto);
  const whyNot = !settings || canTurnOn ? undefined : !settings.featureEnabled
    ? t("Turn Smart Geo on for the company first.")
    : t("The daily face check must cover Smart Geo first. That is set in the face policy, not here.");

  function closeDialog() { setDialog(null); setHasAgreed(false); }

  return (
    <>
      <div className="card" style={{ marginBottom: 16 }}>
        <div className="card-header"><div className="card-title"><i className="ti ti-bolt" /> {t("Live mode")}</div></div>
        <div className="card-body">
          <p style={{ margin: "0 0 12px", fontSize: 13, color: "var(--on-variant)" }}>
            {t("In shadow mode Smart Geo only records and compares. In live mode a verified arrival or departure becomes a real official punch, which feeds attendance and payroll.")}
          </p>
          {live.loading && !settings && <p style={{ fontSize: 13 }}>{t("Loading…")}</p>}
          {settings && (
            <>
              <ul style={{ listStyle: "none", margin: "0 0 4px", padding: 0, display: "grid", gap: 6 }}>
                <StateLine ok={settings.featureEnabled} text={settings.featureEnabled ? t("Smart Geo is on for the company") : t("Smart Geo is off for the company")} />
                <StateLine ok={settings.faceCoversAuto} text={settings.faceCoversAuto ? t("The daily face check covers Smart Geo") : t("The daily face check does not cover Smart Geo")} />
              </ul>
              <SwitchSettingRow
                label={t("Live mode for the company")}
                description={t("Only people moved to live mode below are affected. Everyone else stays in shadow mode.")}
                checked={settings.liveEnabled} busy={live.isBusy} disabled={!settings.liveEnabled && !canTurnOn} note={whyNot}
                onChange={next => (next ? setDialog("turnOn") : void live.setLiveEnabled(false))}
              />
              <div style={{ marginTop: 12 }}>
                <button className="btn btn-filled btn-danger" disabled={live.isBusy || !settings.liveEnabled} onClick={() => setDialog("stop")}>
                  <i className="ti ti-player-stop" /> {t("Emergency stop")}
                </button>
                <span style={{ marginLeft: 10, fontSize: 12.5, color: "var(--on-variant)" }}>{t("Stops new official punches at once. Punches already written stay.")}</span>
              </div>
            </>
          )}
        </div>
      </div>
      <LivePilotCard refreshKey={refreshKey} isBusy={live.isBusy} onSetMode={live.setEmployeeMode} />
      <LiveReviewLists refreshKey={refreshKey} />
      {dialog === "turnOn" && (
        <Modal
          title={t("Turn on live mode?")} onClose={closeDialog} maxWidth={440} closeDisabled={live.isBusy}
          footer={
            <>
              <button className="btn btn-ghost" onClick={closeDialog} disabled={live.isBusy}>{t("Cancel")}</button>
              <button className="btn btn-filled" disabled={!hasAgreed || live.isBusy} onClick={async () => { if (await live.setLiveEnabled(true)) closeDialog(); }}>{t("Turn on live mode")}</button>
            </>
          }
        >
          <p style={{ fontSize: 13 }}>{t("People already in live mode start getting real official punches from now on. You can stop it again at any time.")}</p>
          <label style={{ display: "flex", gap: 8, fontSize: 13, alignItems: "flex-start" }}>
            <input type="checkbox" checked={hasAgreed} onChange={event => setHasAgreed(event.target.checked)} />
            <span>{t("I understand this changes official attendance.")}</span>
          </label>
        </Modal>
      )}
      {dialog === "stop" && (
        <ReasonModal
          title={t("Emergency stop")} confirmLabel={t("Stop live mode")} isDanger isBusy={live.isBusy} onClose={closeDialog}
          intro={t("No new official punches will be written from this moment. People keep their live mode, so it can be turned on again later.")}
          onConfirm={async reason => { if (await live.stopLive(reason)) closeDialog(); }}
        />
      )}
    </>
  );
}
