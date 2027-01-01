"use client";

// The icons in front of the top bar's sections, in the product's icon style: a line drawn in the blue -> violet -> purple
// gradient (#0070F2 -> #5D36FF -> #B84CF0) with one detail in the cyan -> pink accent (#00C2E0 -> #FF4FA0). Drawn on a 24px grid so the
// lines stay crisp at menu size. Each icon gets its own gradient ids, so several on one page never borrow each other's.

import { useId, type ReactNode } from "react";
import { navSectionOf } from "@/lib/navConfig";

type Paint = { line: string; accent: string };

const ICONS: Record<string, (paint: Paint) => ReactNode> = {
  dashboard: ({ line, accent }) => (
    <>
      <path d="M3.5 10.5 12 4l8.5 6.5V19.5a1.5 1.5 0 0 1-1.5 1.5H5a1.5 1.5 0 0 1-1.5-1.5z" stroke={line} />
      <path d="M10 21v-5.5h4V21" stroke={accent} />
    </>
  ),
  announcements: ({ line, accent }) => (
    <>
      <path d="M4 10v4a1 1 0 0 0 1 1h2.5l6.5 4V5L7.5 9H5a1 1 0 0 0-1 1z" stroke={line} />
      <path d="M7.5 15 9 19.5" stroke={line} />
      <path d="M17.5 9.5a3.6 3.6 0 0 1 0 5M19.8 7.3a6.8 6.8 0 0 1 0 9.4" stroke={accent} />
    </>
  ),
  inbox: ({ line, accent }) => (
    <>
      <path d="M5.5 5h13L21 13v5a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 18v-5z" stroke={line} />
      <path d="M3 13h5l1.5 2.5h5L16 13h5" stroke={accent} />
    </>
  ),
  hiring: ({ line, accent }) => (
    <>
      <circle cx="9" cy="8" r="3.2" stroke={line} />
      <path d="M3 20c0-3.3 2.7-5.5 6-5.5 1.4 0 2.6.4 3.6 1" stroke={line} />
      <circle cx="17" cy="15.5" r="3" stroke={accent} />
      <path d="m19.2 17.7 2.3 2.3" stroke={accent} />
    </>
  ),
  "organization-assignment": ({ line, accent }) => (
    <>
      <circle cx="12" cy="8" r="3.1" stroke={line} />
      <path d="M6.5 20c0-3.1 2.5-5.2 5.5-5.2s5.5 2.1 5.5 5.2" stroke={line} />
      <circle cx="5.2" cy="10.2" r="2.1" stroke={accent} />
      <circle cx="18.8" cy="10.2" r="2.1" stroke={accent} />
      <path d="M2.5 18.5c0-2 1.2-3.4 3-3.8M21.5 18.5c0-2-1.2-3.4-3-3.8" stroke={accent} />
    </>
  ),
  "time-management": ({ line, accent }) => (
    <>
      <rect x="3" y="5" width="14.5" height="14" rx="2" stroke={line} />
      <path d="M7 3v4M13.5 3v4M3 10h14.5" stroke={line} />
      <circle cx="18" cy="17" r="4.2" fill={accent} stroke="none" />
      <path d="M18 15v2.1l1.4.9" stroke="#fff" strokeWidth={1.5} />
    </>
  ),
  payroll: ({ line, accent }) => (
    <>
      <rect x="3" y="6" width="18" height="12" rx="2" stroke={line} />
      <path d="M6.5 9.5v5M17.5 9.5v5" stroke={line} />
      <circle cx="12" cy="12" r="2.6" stroke={accent} />
    </>
  ),
  teams: ({ line, accent }) => (
    <>
      <circle cx="8.5" cy="8.5" r="3" stroke={line} />
      <path d="M3 19.5c0-3 2.4-5 5.5-5s5.5 2 5.5 5" stroke={line} />
      <circle cx="17" cy="9.5" r="2.3" stroke={accent} />
      <path d="M16.5 14.6c2.6 0 4.5 1.7 4.5 4.4" stroke={accent} />
    </>
  ),
  admin: ({ line, accent }) => (
    <>
      <path
        d="M10.3 4.3c.4-1.8 3-1.8 3.4 0a1.7 1.7 0 0 0 2.6 1.1c1.5-.9 3.3.8 2.4 2.4a1.7 1.7 0 0 0 1 2.5c1.8.4 1.8 3 0 3.4a1.7 1.7 0 0 0-1 2.6c.9 1.5-.9 3.3-2.4 2.4a1.7 1.7 0 0 0-2.6 1c-.4 1.8-3 1.8-3.4 0a1.7 1.7 0 0 0-2.5-1c-1.6.9-3.3-.9-2.4-2.4a1.7 1.7 0 0 0-1.1-2.6c-1.8-.4-1.8-3 0-3.4a1.7 1.7 0 0 0 1.1-2.5c-.9-1.6.8-3.3 2.4-2.4a1.7 1.7 0 0 0 2.5-1.1z"
        stroke={line}
      />
      <circle cx="12" cy="12" r="3" fill={accent} stroke="none" />
    </>
  ),
  "organization-management": ({ line, accent }) => (
    <>
      <path d="M12 3.5 3 8l9 4.5L21 8z" stroke={line} />
      <path d="m3 12 9 4.5 9-4.5" stroke={line} />
      <path d="m3 16 9 4.5 9-4.5" stroke={accent} />
    </>
  ),
};

// Bar entries whose id is not one of the icon names above but should share one (the role dashboards are dashboards).
const ALIASES: Record<string, string> = { "hr-dashboard": "dashboard", "team-dashboard": "dashboard" };

interface TopNavIconProps {
  /** The bar entry's id: a section ("hiring", "time-management", ...) or a page shown as a direct link ("dashboard", "employees", ...). */
  name: string;
  size?: number;
}

/** The icon for a top-bar entry, or nothing when that entry has none. */
export default function TopNavIcon({ name, size = 15 }: TopNavIconProps) {
  const id = useId().replace(/:/g, "");   // React's ids contain ":", which some browsers reject inside url(#...)
  // A page shown as a plain link (its section has only that one page for this person) borrows its section's icon.
  const draw = ICONS[ALIASES[name] ?? name] ?? ICONS[navSectionOf(name) ?? ""];
  if (!draw) return null;
  const lineId = `navline-${id}`;
  const accentId = `navaccent-${id}`;
  return (
    <svg className="navicon" width={size} height={size} viewBox="0 0 24 24" fill="none" strokeWidth={1.9} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <defs>
        <linearGradient id={lineId} gradientUnits="userSpaceOnUse" x1="2" y1="22" x2="22" y2="2">
          <stop offset="0" stopColor="#0070F2" />
          <stop offset="0.55" stopColor="#5D36FF" />
          <stop offset="1" stopColor="#B84CF0" />
        </linearGradient>
        <linearGradient id={accentId} x1="0" y1="1" x2="1" y2="0">
          <stop offset="0" stopColor="#00C2E0" />
          <stop offset="1" stopColor="#FF4FA0" />
        </linearGradient>
      </defs>
      {draw({ line: `url(#${lineId})`, accent: `url(#${accentId})` })}
    </svg>
  );
}
