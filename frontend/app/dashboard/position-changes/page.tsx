"use client";

// Position Change Approvals. HR approvers and HR Admin review what managers sent; a reporting manager follows the requests they raised;
// HR Admin also has the settings. The server decides which requests each person gets and checks every step (apps/accounts/
// services_position_change_access.py). `?request=<id>` opens that request, which is where the notifications lead.

import { Suspense, useCallback } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useT } from "@/hooks/useI18n";
import { useCurrentUser } from "@/hooks/useCurrentUser";
import { usePermission } from "@/hooks/usePermission";
import { useUrlTab, withTabParam } from "@/hooks/useUrlTab";
import PositionChangeRequests from "./_components/PositionChangeRequests";
import PositionChangeSettingsPanel from "./_components/PositionChangeSettingsPanel";
import "@/components/positionChange/positionChange.css";

const TAB_LABELS = { approvals: "To review", mine: "Raised by me", settings: "Settings" } as const;
type Tab = keyof typeof TAB_LABELS;

export default function PositionChangesPage() {
  return (
    <Suspense fallback={null}>
      <PositionChanges />
    </Suspense>
  );
}

function PositionChanges() {
  const user = useCurrentUser();
  const canApprove = usePermission("employees.approve");
  const canEditEmployees = usePermission("employees.edit");
  const isWorkflowAdmin = usePermission("settings.edit");
  if (!user) return null;   // still reading who is signed in
  const tabs: Tab[] = [
    ...((canApprove && canEditEmployees) || isWorkflowAdmin ? ["approvals" as const] : []), "mine", ...(isWorkflowAdmin ? ["settings" as const] : []),
  ];
  return <PositionChangeTabs tabs={tabs} />;
}

function PositionChangeTabs({ tabs }: { tabs: Tab[] }) {
  const t = useT();
  const router = useRouter();
  const pathname = usePathname();
  const openRequestId = useSearchParams()?.get("request") ?? null;
  const [tab, setTab] = useUrlTab<Tab>(tabs, tabs[0]);

  const setOpenRequest = useCallback((requestId: string | null) => {
    router.replace(`${pathname}${withTabParam(window.location.search, "request", requestId)}`, { scroll: false });
  }, [router, pathname]);

  return (
    <div className="pcr-page">
      <div className="pagehead">
        <div>
          <h1>{t("Position Change")} <em className="hl">{t("Approvals")}</em></h1>
          <p className="lede">{t("A position changes only after HR approves the request.")}</p>
        </div>
      </div>
      {tabs.length > 1 && (
        <div className="pcr-tabs" role="tablist" aria-label={t("Position Change Approvals")}>
          {tabs.map(name => (
            <button key={name} type="button" role="tab" aria-selected={tab === name} onClick={() => setTab(name)}>{t(TAB_LABELS[name])}</button>
          ))}
        </div>
      )}
      {tab === "settings"
        ? <PositionChangeSettingsPanel />
        : <PositionChangeRequests key={tab} scope={tab} openRequestId={openRequestId} onOpenRequest={setOpenRequest} />}
    </div>
  );
}
