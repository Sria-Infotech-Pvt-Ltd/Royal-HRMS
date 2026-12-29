"use client";

import { useEffect, useMemo, useState } from "react";
import { API } from "@/lib/api/endpoints";
import clientApi from "@/lib/clientApi";
import { buildEmailPreview, escapeHtml, renderTemplateVars, type CompanyInfo } from "@/lib/emailPreview";
import { useCurrentUser } from "@/hooks/useCurrentUser";
import { useFetch } from "@/hooks/useFetch";
import type { MasterListState } from "@/components/masterData/MasterDataHint";
import type { EmailTemplate } from "@/app/dashboard/interview-list/_data";

export type ApprovalAction = "approve" | "reject";
export type ApprovalKind = "leave" | "expense";

export interface TemplateGroup {
  category:  string;
  templates: EmailTemplate[];
}

interface Options {
  /** Off: nothing is fetched and no template is offered. */
  enabled:        boolean;
  action:         ApprovalAction;
  kind?:          ApprovalKind;
  /** The leave request id / expense_number, so the server fills in every real value of this record. */
  entityId?:      string | number;
  employeeName:   string;
  employeeEmail?: string;
  autoVars?:      Record<string, string>;
  /** The approver's remarks as typed: they fill the template's {remarks} in the preview. */
  remarks:        string;
}

export interface ApprovalEmail {
  groups:          TemplateGroup[];
  loading:         boolean;
  failed:          boolean;
  /** How the template list is doing, for the "(+) Add" when there is none. */
  templateList:    MasterListState;
  /** null: "Don't notify the employee". */
  selected:        EmailTemplate | null;
  /** A template name, or "" for "Don't notify the employee". */
  choose:          (name: string) => void;
  /** Template variables nothing could fill in: the approver types them. */
  manualVars:      Record<string, string>;
  setManualVar:    (key: string, value: string) => void;
  hasUnfilledVars: boolean;
  subject:         string;
  html:            string;
  /** Every value the preview used, sent to the server as extra_context. */
  context:         Record<string, string>;
}

const NONE: Record<string, string> = {};

/** The notification email offered when approving / rejecting a leave or expense request. */
export function useApprovalEmail(o: Options): ApprovalEmail {
  const templates = useFetch<{ results?: Record<string, EmailTemplate[]> }>(o.enabled ? API.settings.emailTemplates : null);
  const company = useFetch<CompanyInfo>(o.enabled ? API.settings.company : null);
  const serverContext = useServerContext(o.enabled, o.kind, o.entityId);
  const context = useAutoContext(o, company.data, serverContext);
  const [choice, setChoice] = useState<string | null>(null);
  const [typed, setTyped] = useState<Record<string, string>>(NONE);

  const groups = useMemo(() => relevantGroups(templates.data?.results, o.kind), [templates.data, o.kind]);
  const all = groups.flatMap(g => g.templates);
  const selected = choice === null ? pickDefaultTemplate(all, o.action) : all.find(tpl => tpl.name === choice) ?? null;
  const manualKeys = (selected?.available_variables ?? []).filter(v => lookup(context, v) === undefined);
  const manualVars = Object.fromEntries(manualKeys.map(key => [key, typed[key] ?? ""]));
  const values = { ...context, ...manualVars };

  return {
    groups,
    loading:         templates.loading,
    failed:          !!templates.error,
    templateList:    templates,
    selected,
    choose:          name => { setChoice(name); setTyped(NONE); },
    manualVars,
    setManualVar:    (key, value) => setTyped(prev => ({ ...prev, [key]: value })),
    hasUnfilledVars: Object.values(manualVars).some(v => !v.trim()),
    subject:         selected ? renderTemplateVars(selected.subject, values) : "",
    html:            selected ? buildEmailPreview(renderTemplateVars(selected.body, values), company.data) : "",
    context:         values,
  };
}

/** Every value the server resolves for this record: the source of truth wherever it overlaps the client's guesses. */
function useServerContext(enabled: boolean, kind?: ApprovalKind, entityId?: string | number): Record<string, string> {
  const [context, setContext] = useState<Record<string, string>>(NONE);
  useEffect(() => {
    if (!enabled || !kind || !entityId) return;
    let live = true;
    clientApi
      .post<{ data: { context: Record<string, string> } }>(API.settings.resolveTemplateContext, {
        entity_type: kind === "leave" ? "leave_request" : "expense",
        entity_id:   entityId,
      })
      .then(res => { if (live) setContext(res.data?.data?.context ?? NONE); })
      .catch(() => { if (live) setContext(NONE); });
    return () => { live = false; };
  }, [enabled, kind, entityId]);
  return context;
}

function useAutoContext(o: Options, company: CompanyInfo | null, serverContext: Record<string, string>) {
  const currentUser = useCurrentUser();
  const { employeeName, employeeEmail, autoVars, remarks } = o;
  return useMemo<Record<string, string>>(() => {
    const parts = employeeName.trim().split(/\s+/);
    const fname = parts[0] ?? employeeName;
    const lname = parts.length > 1 ? parts[parts.length - 1] : "";
    const companyName = company?.company_name ?? "";
    const approverName = currentUser?.name ?? "";
    const approverRole = currentUser?.designation ?? "";
    const ctx: Record<string, string> = {
      FULL_NAME: employeeName, full_name: employeeName, EMPLOYEE_NAME: employeeName, employee_name: employeeName,
      FNAME: fname, fname, LNAME: lname, lname,
      EMAIL: employeeEmail ?? "", email: employeeEmail ?? "",
      COMPANY: companyName, COMPANY_NAME: companyName, company_name: companyName, company: companyName,
      APPROVER_NAME: approverName, approver_name: approverName, APPROVER_ROLE: approverRole, approver_role: approverRole,
    };
    for (const [key, value] of Object.entries(autoVars ?? NONE)) {
      ctx[key] = value;
      ctx[key.toUpperCase()] = value;
      ctx[key.toLowerCase()] = value;
    }
    // Escaped like the server escapes the saved reason, so the preview shows what the employee will get.
    const typedRemarks = escapeHtml(remarks.trim());
    return { ...ctx, ...serverContext, remarks: typedRemarks, REMARKS: typedRemarks };
  }, [employeeName, employeeEmail, company, currentUser, autoVars, serverContext, remarks]);
}

function lookup(ctx: Record<string, string>, key: string): string | undefined {
  return ctx[key] ?? ctx[key.toUpperCase()] ?? ctx[key.toLowerCase()];
}

/** Only templates meant for this record type ("leave_*" / "expense_*"): others' variables can never resolve for it. */
function relevantGroups(grouped: Record<string, EmailTemplate[]> | undefined, kind?: ApprovalKind): TemplateGroup[] {
  const isRelevant = (tpl: EmailTemplate) => tpl.is_active && (!kind || tpl.name.startsWith(`${kind}_`));
  return Object.entries(grouped ?? {})
    .map(([category, items]) => ({ category, templates: items.filter(isRelevant) }))
    .filter(group => group.templates.length > 0);
}

/** The template for this decision ("…approved" / "…rejected"), else the first one offered. */
export function pickDefaultTemplate(templates: EmailTemplate[], action: ApprovalAction): EmailTemplate | null {
  const outcome = action === "approve" ? ["approved", "granted", "accepted"] : ["rejected", "declined", "denied"];
  const matches = (tpl: EmailTemplate) => {
    const text = `${tpl.name} ${tpl.display_name}`.toLowerCase();
    return outcome.some(word => text.includes(word));
  };
  return templates.find(matches) ?? templates[0] ?? null;
}
