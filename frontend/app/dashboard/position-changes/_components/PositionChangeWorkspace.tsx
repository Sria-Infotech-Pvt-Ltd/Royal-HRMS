"use client";

// Requests for a new position, wherever they are shown: the Inbox section "Position Changes", and /dashboard/position-changes for
// somebody without an Inbox. HR approvers and HR Admin review what managers sent, a reporting manager follows the requests they
// raised, HR Admin also has the settings. The server decides which requests each person gets and checks every step (apps/accounts/
// services_position_change_access.py). `?request=<id>` opens that request, which is where the notifications lead.

import { useCallback } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCurrentUser } from "@/hooks/useCurrentUser";
import { useT } from "@/hooks/useI18n";
import { useMayReviewPositionChanges } from "@/hooks/useMayReviewPositionChanges";
import { usePermission } from "@/hooks/usePermission";
import { useUrlTab, withTabParam } from "@/hooks/useUrlTab";
import PositionChangeRequests from "./PositionChangeRequests";
import PositionChangeSettingsPanel from "./PositionChangeSettingsPanel";
import "@/components/positionChange/positionChange.css";

const TAB_LABELS = { approvals: "To review", mine: "Raised by me", settings: "Settings" } as const;
type Tab = keyof typeof TAB_LABELS;

export default function PositionChangeWorkspace() {
  const user = useCurrentUser();
  const mayReview = useMayReviewPositionChanges();
  const isWorkflowAdmin = usePermission("settings.edit");
  if (!user) return null;   // still reading who is signed in
  const tabs: Tab[] = [...(mayReview ? ["approvals" as const] : []), "mine", ...(isWorkflowAdmin ? ["settings" as const] : [])];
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
