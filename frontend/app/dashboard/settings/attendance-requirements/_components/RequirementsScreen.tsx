"use client";

// Settings -> Requirements before marking attendance: three tabs. The server checks permission on every call; a refusal shows a notice.
import { useState } from "react";
import { useT } from "@/hooks/useI18n";
import { useRequirementsSettings } from "@/hooks/useRequirementsSettings";
import RequirementsSettingsTab from "./RequirementsSettingsTab";
import MissingTab from "./MissingTab";
import BlockedAttemptsTab from "./BlockedAttemptsTab";
import WaiversTab from "./WaiversTab";

const REFUSED = 403;
type TabId = "rules" | "missing" | "blocked" | "waivers";
const TABS: { id: TabId; label: string; icon: string }[] = [
  { id: "rules", label: "Requirements", icon: "ti-list-check" },
  { id: "missing", label: "Who is missing", icon: "ti-users" },
  { id: "blocked", label: "Blocked attempts", icon: "ti-lock" },
  { id: "waivers", label: "Waivers", icon: "ti-shield-check" },
];

export default function RequirementsScreen() {
  const t = useT();
  const [tab, setTab] = useState<TabId>("rules");
  const settings = useRequirementsSettings();

  if (settings.status === REFUSED) {
    return <div className="alert alert-warn" role="alert"><i className="ti ti-lock" /><span>{t("You do not have access to these settings. Ask an administrator for Settings access.")}</span></div>;
  }

  return (
    <>
      <div className="tabs" role="tablist">
        {TABS.map(item => (
          <button key={item.id} type="button" role="tab" aria-selected={tab === item.id} className={`tab${tab === item.id ? " active" : ""}`} onClick={() => setTab(item.id)}>
            <i className={`ti ${item.icon}`} style={{ marginRight: 5 }} />{t(item.label)}
          </button>
        ))}
      </div>
      {tab === "rules" && <RequirementsSettingsTab settings={settings} />}
      {tab === "missing" && <MissingTab requirements={settings.items} canEdit={settings.canWaive} />}
      {tab === "blocked" && <BlockedAttemptsTab requirements={settings.items} />}
      {tab === "waivers" && <WaiversTab />}
    </>
  );
}
