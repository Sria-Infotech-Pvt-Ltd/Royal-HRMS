---
name: aira-design-system
description: The AIRA HRMS design system - colour and shape tokens, shared components and the screen patterns to reuse. Read before designing or building any screen so it matches the rest of the product.
---
# AIRA design system

Tokens live in `frontend/app/aira-theme.css` (`:root`, with dark-mode overrides) - always use the variable, never a hex value in a component.

| Token | Light value | Use |
|---|---|---|
| `--ground` / `--surface` / `--surface-2` / `--sunken` | #f6f7fb / #fff / #fafbfe / #f4f5fa | page, cards, raised and inset areas |
| `--ink` / `--ink-2` / `--muted` / `--faint` | #14151f / #3d4152 / #6b7183 / #9aa1b2 | text, strongest to weakest |
| `--line` / `--line-soft` | #e8eaf1 / #f1f3f8 | borders, dividers |
| `--brand` / `--brand-2` / `--brand-tint` / `--brand-ink` | #7c3aed / #6d28d9 / #f3eefe / #6425d5 | primary actions, active state |
| `--ok` `--warn` `--crit` `--info` (+ `-bg`) | green / amber / red / blue | status chips and alerts |
| `--r-card` / `--r-field` | 16px / 10px | card and input radius |
| `--sans` | Inter | all text (self-hosted, never Google Fonts) |

Icon style (top bar, `frontend/components/dashboard/TopNavIcon.tsx`): 24px grid line icons, stroke 1.9, line gradient
#0070F2 -> #5D36FF -> #B84CF0 with one accent detail #00C2E0 -> #FF4FA0. Elsewhere: Tabler icons (`ti ti-*`).

## Components to reuse
`RefModal` (all modals), `DateInput`, `FieldError`, `Pagination` (`components/shared/`), `HolderAvatar` (photo or initials),
`PoweredBy`, `BrandMark` + `AiraWordmark` (top-left brand), `useFetch` for data (never useState+useEffect fetching).

## Screen patterns
- Page header: title with an italic brand-coloured second word ("Employee *directory*"), one-line lede, actions on the right.
- KPI row: 4 stat cards (label, big number, one-line sub, icon chip).
- List screen: panel with toolbar (search + filters), sticky table header, pager pinned at the bottom; "fit" pages fill the screen width.
- Charts (org chart): fit to screen, zoom and drag, `oc-*` styles in `orgChartStyles.ts`.
- Every user-visible string goes through `t()` and needs all 12 languages (`lib/i18n`); the translation test fails otherwise.

## Target practice (team brief)
> Merged from the team brief (aira-claude-team, 29 Nov 2026). It was written for a multi-tenant product: AIRA today is one
> company per installation, so read "tenant" as that installation and, inside it, branch / reporting-line scope. Paths, tables
> and tools named below that do not exist yet (a `statutory_rates` table, `tests/security/cross_tenant/`, `docs/adr/`, SSO, MFA)
> are targets, not current code. Where this section and the code-based section above disagree, the section above describes what
> exists today; this one describes where it should go.

## Core components
Button (primary, secondary, danger, ghost), Input, Select, DatePicker (DD MMM YYYY), MoneyInput (INR, Indian grouping), DataTable (sort, filter, column chooser, bulk select, export), Status chip, Approval timeline, Side sheet for edit, Confirm dialog (shows the impact), Empty state, Skeleton loader, Toast, File upload with progress and validation, Masked field (bank, PAN) with reveal permission.

## Page patterns
- ESS home: today (attendance, pending actions), quick actions (apply leave, payslip, tax declaration), announcements.
- List page: filters left or top, DataTable, bulk actions bar appears on selection.
- Record page: header with key facts and status, tabs (Profile, Job, Pay, Leave, Documents, History).
- Approval inbox: grouped by type, approve or reject with comment, bulk approve only for low-risk types (leave), never for salary or bank changes.
- Payroll run: stepper (Inputs, Compute, Review variances, Approve, Post, Pay) with locked steps after approval.

## Content rules
- Plain language: "Your leave request was sent to Priya" not "Request submitted successfully".
- Numbers: INR symbol, Indian grouping, two decimals in payroll, none in summaries.
- Errors say what happened and how to fix it.
- Never show full bank account, PAN or Aadhaar reference by default.
