"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { hasModule, moduleForPath } from "@/lib/modules";
import { useModules } from "@/lib/modulesContext";
import { usePermission } from "@/hooks/usePermission";

const SETTINGS_ITEMS = [
  { id: "company",            cat: "company", icon: "ti-building",        iconClass: "sc-company", label: "Company Info",          desc: "Name, GST, address, registration details" },
  { id: "departments",        cat: "company", icon: "ti-sitemap",         iconClass: "sc-company", label: "Departments & Designations", desc: "Organisation structure and job titles" },
  { id: "permissions",        cat: "company", icon: "ti-shield-lock",     iconClass: "sc-company", label: "Roles & Permissions",   desc: "Role-based access control for all users" },
  { id: "leave-policy",       cat: "modules", icon: "ti-beach",           iconClass: "sc-modules", label: "Leave Policy",          desc: "Configure leave types, accruals and limits" },
  { id: "approval-rules",     cat: "modules", icon: "ti-sitemap",         iconClass: "sc-modules", label: "Approval Rules",        desc: "Who approves leave, work from home, expenses, attendance corrections, resignation and loans" },
  { id: "holiday-calendar",   cat: "modules", icon: "ti-calendar-event",  iconClass: "sc-modules", label: "Holiday Calendar",      desc: "Manage national, regional and company holidays" },
  { id: "payroll-config",     cat: "modules", icon: "ti-report-money",    iconClass: "sc-modules", label: "Payroll Rules",         desc: "Salary components, tax slabs and statutory" },
  { id: "attendance-config",  cat: "modules", icon: "ti-clock",           iconClass: "sc-modules", label: "Attendance Rules",      desc: "Shift timings, late marks and overtime" },
  { id: "assessment-config",  cat: "modules", icon: "ti-clipboard-check", iconClass: "sc-modules", label: "Assessment Config",     desc: "Pass percentage, attempt limits and time settings" },
  { id: "onboarding-fields",  cat: "modules", icon: "ti-forms",           iconClass: "sc-modules", label: "Onboarding Fields",     desc: "Show, hide, require, or add fields on the employee onboarding wizard" },
  { id: "referral-rules",     cat: "modules", icon: "ti-user-plus",       iconClass: "sc-modules", label: "Referral Rules",        desc: "Manage the rules and bonus details shown on the Referral page" },
  { id: "application-forms",  cat: "modules", icon: "ti-file-text",       iconClass: "sc-modules", label: "Application Forms",     desc: "Build and publish the forms candidates fill in through application links" },
  { id: "notice-period",      cat: "modules", icon: "ti-hourglass",       iconClass: "sc-modules", label: "Notice Period",         desc: "Assign each employee's notice period for resignations" },
  { id: "assets",             cat: "modules", icon: "ti-package",         iconClass: "sc-modules", label: "Assets",                desc: "Track company equipment and assign it to employees" },
  { id: "email-templates",    cat: "comm",    icon: "ti-mail",            iconClass: "sc-comm",    label: "Email Templates",       desc: "Customize transactional emails and birthday wish settings" },
  { id: "smtp",               cat: "comm",    icon: "ti-server",          iconClass: "sc-comm",    label: "SMTP Settings",         desc: "Outgoing email server configuration" },
  { id: "notifications",      cat: "comm",    icon: "ti-bell",            iconClass: "sc-comm",    label: "Notifications",         desc: "In-app and email notification preferences" },
  { id: "employee-code",      cat: "company", icon: "ti-id-badge",        iconClass: "sc-company", label: "Employee ID Format",    desc: "Prefix, padding, and starting number for employee codes" },
  { id: "id-card",            cat: "company", icon: "ti-id",              iconClass: "sc-company", label: "ID Card",               desc: "Employee ID card design, terms and authorised signature" },
  { id: "audit",              cat: "system",  icon: "ti-history",         iconClass: "sc-system",  label: "Audit Log",             desc: "View all system actions and changes" },
] as const;

const CATS = [
  { id: "all",     icon: "ti-grid-dots", label: "All Settings" },
  { id: "company", icon: "ti-building",  label: "Company" },
  { id: "modules", icon: "ti-stack-2",   label: "Modules" },
  { id: "comm",    icon: "ti-mail",      label: "Communication" },
  { id: "system",  icon: "ti-server",    label: "System" },
] as const;

type CatId = "all" | "company" | "modules" | "comm" | "system";

const ITEM_ROUTES: Record<string, string> = {
  company:                "/dashboard/settings/company",
  permissions:            "/dashboard/settings/permissions",
  departments:            "/dashboard/settings/departments",
  smtp:                   "/dashboard/settings/smtp",
  "email-templates":      "/dashboard/settings/email-templates",
  audit:                  "/dashboard/settings/audit",
  "employee-code":        "/dashboard/settings/employee-code",
  "id-card":              "/dashboard/settings/id-card",
  "leave-policy":         "/dashboard/settings/leave-policy",
  "holiday-calendar":     "/dashboard/settings/holiday-calendar",
  "approval-rules":       "/dashboard/settings/approval-rules",
  "attendance-config":    "/dashboard/settings/attendance-config",
  "payroll-config":       "/dashboard/settings/payroll-config",
  "assessment-config":    "/dashboard/settings/assessment-config",
  "onboarding-fields":    "/dashboard/settings/onboarding-fields",
  "referral-rules":       "/dashboard/settings/referral-rules",
  "application-forms":    "/dashboard/settings/application-forms",
  "notifications":        "/dashboard/settings/notifications",
  "assets":               "/dashboard/settings/assets",
  "notice-period":        "/dashboard/settings/notice-period",
};

const COMING_SOON_ITEMS = new Set<string>([]);

export default function SettingsPage() {
  const router = useRouter();
  const [activeCat, setActiveCat] = useState<CatId>("all");

  const modules = useModules();
  // Application Forms is opened with recruitment.view (same as the Interview List), not settings access.
  const canViewRecruitment = usePermission("recruitment.view");
  const visible = (activeCat === "all"
    ? SETTINGS_ITEMS
    : SETTINGS_ITEMS.filter((i) => i.cat === activeCat))
    .filter((i) => hasModule(modules, moduleForPath(ITEM_ROUTES[i.id] ?? "")))
    .filter((i) => i.id !== "application-forms" || canViewRecruitment);

  return (
    <div>
      <div className="page-header">
        <div>
          <div className="page-title">Settings</div>
          <div className="page-sub">Configure all Royal HRMS modules from one place</div>
        </div>
      </div>

      {/* Category pills */}
      <div className="settings-cats">
        {CATS.map((c) => (
          <button
            key={c.id}
            className={`settings-cat-pill${activeCat === c.id ? " active" : ""}`}
            onClick={() => setActiveCat(c.id)}
          >
            <i className={`ti ${c.icon}`} /> {c.label}
          </button>
        ))}
      </div>

      {/* Settings card grid */}
      <div className="settings-cards-grid">
        {visible.map((item) => {
          const isSoon = COMING_SOON_ITEMS.has(item.id);
          return (
            <div
              key={item.id}
              className="settings-card-tile"
              style={{ cursor: isSoon ? "default" : "pointer", opacity: isSoon ? 0.7 : 1 }}
              onClick={() => {
                const route = ITEM_ROUTES[item.id];
                if (route) router.push(route);
              }}
            >
              <div className={`settings-card-icon ${item.iconClass}`}>
                <i className={`ti ${item.icon}`} />
              </div>
              <div className="settings-card-body">
                <div className="settings-card-name" style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  {item.label}
                  {isSoon && (
                    <span style={{ fontSize: 9, fontWeight: 700, background: "var(--outline-v)", color: "var(--outline)", padding: "1px 6px", borderRadius: 4, letterSpacing: "0.04em" }}>
                      SOON
                    </span>
                  )}
                </div>
                <div className="settings-card-desc">{item.desc}</div>
              </div>
              {!isSoon && (
                <i className="ti ti-chevron-right" style={{ fontSize: 16, color: "var(--outline)", marginLeft: "auto", alignSelf: "center" }} />
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
