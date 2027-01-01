import type { ApprovalLinkFilters } from "@/lib/approvalLink";
import type { ApprovalSectionKey } from "@/lib/approvalSections";

/** One workflow on the My Approvals overview. */
export interface InboxRow {
  key: string;
  label: string;
  scope: string;
  /** null: the row has no number of its own. */
  pending: number | null;
  mine: number | null;
  section: ApprovalSectionKey;
  /** What the tab opens on: a request-type row opens Team Approvals on that type's tab. */
  filters?: ApprovalLinkFilters;
  /** Overrides going to a tab: the row opens something in place, or another page, instead. */
  open?: () => void;
}
