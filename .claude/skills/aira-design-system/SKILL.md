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
