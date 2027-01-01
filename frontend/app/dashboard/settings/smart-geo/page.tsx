"use client";

// Settings -> Smart Geo Attendance: one page with two tabs. "People & phones" is who Smart Geo records and their phones;
// "Rules" is the limits, time windows, push reminders and notice texts. The tab is in the address (?tab=rules) so it can be linked.

import { Suspense, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useT } from "@/hooks/useI18n";
import SmartGeoScreen from "./_components/SmartGeoScreen";
import LiveModeScreen from "./_components/LiveModeScreen";
import SmartGeoRulesScreen from "../smart-geo-rules/_components/SmartGeoRulesScreen";

type SmartGeoTab = "people" | "rules" | "live";

function initialTab(value: string | null): SmartGeoTab {
  return value === "rules" || value === "live" ? value : "people";
}

function SmartGeoTabs() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const t = useT();
  const [tab, setTab] = useState<SmartGeoTab>(initialTab(searchParams.get("tab")));

  function choose(next: SmartGeoTab) {
    setTab(next);
    router.replace(next === "people" ? "/dashboard/settings/smart-geo" : `/dashboard/settings/smart-geo?tab=${next}`, { scroll: false });
  }

  return (
    <>
      <div className="tabs" role="tablist" aria-label={t("Smart Geo sections")}>
        <button role="tab" aria-selected={tab === "people"} className={`tab${tab === "people" ? " active" : ""}`} onClick={() => choose("people")}>
          <i className="ti ti-map-pin mr-1.5" />{t("People & phones")}
        </button>
        <button role="tab" aria-selected={tab === "rules"} className={`tab${tab === "rules" ? " active" : ""}`} onClick={() => choose("rules")}>
          <i className="ti ti-adjustments mr-1.5" />{t("Rules")}
        </button>
        <button role="tab" aria-selected={tab === "live"} className={`tab${tab === "live" ? " active" : ""}`} onClick={() => choose("live")}>
          <i className="ti ti-bolt mr-1.5" />{t("Live mode")}
        </button>
      </div>
      {tab === "people" ? <SmartGeoScreen /> : tab === "rules" ? <SmartGeoRulesScreen /> : <LiveModeScreen />}
    </>
  );
}

export default function SmartGeoSettingsPage() {
  const router = useRouter();
  const t = useT();

  return (
    <>
      <div className="page-header">
        <div>
          <div className="page-title">{t("Smart Geo Attendance")}</div>
          <div className="page-sub">{t("Who Smart Geo records, their phones, and the limits, time windows, reminders and notice texts")}</div>
        </div>
        <div className="page-actions">
          <button className="btn btn-ghost" onClick={() => router.push("/dashboard/settings")}>
            <i className="ti ti-arrow-left" /> {t("Back")}
          </button>
        </div>
      </div>

      <Suspense fallback={null}>
        <SmartGeoTabs />
      </Suspense>
    </>
  );
}
