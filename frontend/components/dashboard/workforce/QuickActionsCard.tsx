"use client";

// Shortcuts to the most common HR tasks. Each tile shows only when the viewer holds the permission its page needs, so nobody is
// offered a button that leads to a refusal (same gates as the top menu, lib/navConfig.ts).

import { useRouter } from "next/navigation";
import type { ReactNode } from "react";
import { useT } from "@/hooks/useI18n";
import { useAnyPermission, usePermission } from "@/hooks/usePermission";
import { ALL_NAV, isSection } from "@/lib/navConfig";
import { WfIcon } from "@/components/dashboard/WorkforceWidgets";
import { WfxIcon } from "./WfxIcon";

interface Action { key: string; label: string; icon: ReactNode; tone: string; href?: string; onClick?: () => void; isAllowed: boolean }

interface Props { canExport: boolean; isExporting: boolean; onExport: () => void }

// The Approvals page's own permissions (lib/navConfig.ts), so the tile shows exactly when the menu entry does.
const APPROVALS_PERMISSIONS: string[] = ALL_NAV.flatMap(entry => (!isSection(entry) && entry.id === "approvals" ? [entry.permission ?? []].flat() : []));

export default function QuickActionsCard({ canExport, isExporting, onExport }: Props) {
  const t = useT();
  const router = useRouter();
  const canHire = usePermission("employees.create");
  const canViewEmployees = usePermission("employees.view");
  const canRecruit = usePermission("recruitment.view");
  const canApprove = useAnyPermission(...APPROVALS_PERMISSIONS);
  const canPayroll = usePermission("payroll.view");
  // "Run payroll" only for someone who can process it; a view-only payroll user gets a plain "Payroll" shortcut.
  const canRunPayroll = usePermission("payroll.edit");
  const canAnnounce = usePermission("announcements.create");
  const canReport = useAnyPermission("reports.view", "employees.export");
  const canDecideExits = usePermission("separation.approve");

  const actions: Action[] = [
    { key: "hire", label: t("Add employee"), icon: WfIcon.userPlus, tone: "brand", href: "/dashboard/employees?action=hire", isAllowed: canHire },
    { key: "candidates", label: t("Candidates"), icon: WfxIcon.briefcase, tone: "info", href: "/dashboard/interview-list", isAllowed: canRecruit },
    { key: "approve", label: t("Approve requests"), icon: WfIcon.check, tone: "ok", href: "/dashboard/approvals", isAllowed: canApprove },
    { key: "payroll", label: canRunPayroll ? t("Run payroll") : t("Payroll"), icon: WfxIcon.coins, tone: "warn", href: "/dashboard/payroll", isAllowed: canPayroll },
    { key: "directory", label: t("Employee directory"), icon: WfxIcon.directory, tone: "brand", href: "/dashboard/employees", isAllowed: canViewEmployees },
    { key: "reports", label: t("Reports"), icon: WfxIcon.chart, tone: "info", href: "/dashboard/reports", isAllowed: canReport },
    { key: "leave", label: t("Apply leave"), icon: WfxIcon.beach, tone: "ok", href: "/dashboard/ess?tab=leave", isAllowed: true },
    { key: "exits", label: t("Process exits"), icon: WfxIcon.exit, tone: "crit", href: "/dashboard/separation", isAllowed: canDecideExits },
    { key: "announce", label: t("Create announcement"), icon: WfxIcon.megaphone, tone: "warn", href: "/dashboard/announcements", isAllowed: canAnnounce },
    { key: "export", label: isExporting ? t("Exporting…") : t("Export workforce report"), icon: WfIcon.report, tone: "brand", onClick: onExport, isAllowed: canExport },
  ];

  return (
    <section className="wf-card wfx-card" aria-labelledby="wfx-qa-title">
      <header className="wfx-card-head">
        <span className="wfx-head-ico">{WfxIcon.bolt}</span>
        <div>
          <h2 id="wfx-qa-title">{t("Quick actions")}</h2>
          <p>{t("Common tasks for your current role.")}</p>
        </div>
      </header>
      <div className="wfx-actions">
        {actions.filter(action => action.isAllowed).map(action => (
          <button
            key={action.key} type="button" className="wfx-action"
            onClick={action.onClick ?? (() => action.href && router.push(action.href))}
            disabled={action.key === "export" && isExporting}
          >
            <span className={`wfx-action-ico ${action.tone}`}>{action.icon}</span>
            <span>{action.label}</span>
          </button>
        ))}
      </div>
    </section>
  );
}
