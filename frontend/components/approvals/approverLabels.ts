import { tr } from "@/lib/i18n/tr";
import type { ApprovalRuleSummary, ApproverOption, PersonRef } from "@/types/approvers";

/** "Name — Role · Branch · Department", leaving out whatever is blank. */
export function optionLabel(person: Pick<ApproverOption, "full_name" | "role" | "branch" | "department">): string {
  const where = [person.branch, person.department].filter(Boolean).join(" · ");
  return [tr("{name} — {role}", { name: person.full_name, role: person.role || tr("No role set") }), where].filter(Boolean).join(" · ");
}

/** "Name — Role" for a person already chosen or named on a screen. */
export function personLine(person: PersonRef): string {
  return tr("{name} — {role}", { name: person.full_name, role: person.role || tr("No role set") });
}

/** What L1 and L2 are called: by the approval rule for leave when it gives a level to HR or the department head. */
export function stageLabels(rule: ApprovalRuleSummary): { l1: string; l2: string } {
  return {
    l1: rule.l1_kind === "hr" ? tr("L1 HR approver") : tr("L1 approver"),
    l2: rule.l2_kind === "hr" ? tr("L2 HR approver") : rule.l2_kind === "department_head" ? tr("L2 approver (department head)") : tr("L2 approver"),
  };
}
