"use client";

// The company-wide Smart Geo switch. Nothing works for anyone while it is off, whatever is set for branches and people.
import SwitchSettingRow from "@/components/SwitchSettingRow";
import { useT } from "@/hooks/useI18n";
import { useSmartGeoSettings } from "@/hooks/useSmartGeoSettings";

export default function SmartGeoMasterCard() {
  const t = useT();
  const { settings, loading, error, isSaving, setEnabled } = useSmartGeoSettings();

  return (
    <div className="card" style={{ marginBottom: 16 }}>
      <div className="card-header"><div className="card-title"><i className="ti ti-map-pin" /> {t("Smart Geo for the company")}</div></div>
      <div className="card-body">
        {loading && !settings && <p style={{ fontSize: 13, color: "var(--on-variant)" }}>{t("Loading…")}</p>}
        {error && !settings && <p role="alert" style={{ fontSize: 13, color: "var(--error)" }}>{t("Could not load the Smart Geo switch.")}</p>}
        {settings && (
          <SwitchSettingRow
            label={t("Smart Geo Attendance")}
            description={t("Records when people arrive at and leave their office, as evidence next to normal Punch In and Out. It does not change official attendance.")}
            checked={settings.isEnabled} busy={isSaving} onChange={setEnabled}
          />
        )}
      </div>
    </div>
  );
}
