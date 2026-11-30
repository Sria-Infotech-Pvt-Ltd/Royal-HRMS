// Line icons for the Workforce dashboard widgets that the shared WfIcon set (WorkforceWidgets.tsx) does not have.
// Same drawing style: 24px grid, 1.8 stroke, round caps, colour from currentColor.

import type { ReactNode } from "react";

const icon = (children: ReactNode, size = 18) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    {children}
  </svg>
);

export const WfxIcon = {
  briefcase: icon(<><rect x="3" y="7" width="18" height="13" rx="2.5" /><path d="M9 7V5.5A1.5 1.5 0 0 1 10.5 4h3A1.5 1.5 0 0 1 15 5.5V7M3 12.5h18" /></>),
  clipboard: icon(<><rect x="5" y="4.5" width="14" height="16.5" rx="2.5" /><path d="M9 4.5V3.8A.8.8 0 0 1 9.8 3h4.4a.8.8 0 0 1 .8.8v.7M8.5 12l2 2 4-4.5" /></>),
  coins: icon(<><ellipse cx="12" cy="6.5" rx="7" ry="3" /><path d="M5 6.5v5c0 1.7 3.1 3 7 3s7-1.3 7-3v-5M5 11.5v5c0 1.7 3.1 3 7 3s7-1.3 7-3v-5" /></>),
  target: icon(<><circle cx="12" cy="12" r="8.5" /><circle cx="12" cy="12" r="4.5" /><circle cx="12" cy="12" r="1" /></>),
  layers: icon(<><path d="m12 3 9 5-9 5-9-5z" /><path d="m3 13 9 5 9-5" /></>),
  bolt: icon(<path d="M13 2 4.5 13.5H12L11 22l8.5-11.5H12z" />),
  megaphone: icon(<><path d="M4 10v4a1 1 0 0 0 1 1h2l6 4V5L7 9H5a1 1 0 0 0-1 1z" /><path d="M17 9a4 4 0 0 1 0 6" /></>),
  directory: icon(<><rect x="3" y="4.5" width="18" height="15" rx="2.5" /><circle cx="9" cy="11" r="2.2" /><path d="M5.8 16.5c.6-1.6 1.8-2.4 3.2-2.4s2.6.8 3.2 2.4M14.5 10h3.5M14.5 13.5h3.5" /></>),
  chart: icon(<><path d="M4 20V10M10 20V4M16 20v-7M21 20H3" /></>),
  beach: icon(<><path d="M12 21V9" /><path d="M4 9a8 8 0 0 1 16 0z" /><path d="M3 21h18" /></>),
  exit: icon(<><path d="M14 4h4a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-4" /><path d="M10 16l-4-4 4-4M6 12h10" /></>),
  sparkle: icon(<path d="M12 3c.8 4.6 2.4 6.2 7 7-4.6.8-6.2 2.4-7 7-.8-4.6-2.4-6.2-7-7 4.6-.8 6.2-2.4 7-7z" />, 16),
  arrowUp: icon(<path d="m12 5-6 7h4v7h4v-7h4z" />, 12),
  arrowDown: icon(<path d="m12 19 6-7h-4V5h-4v7H6z" />, 12),
  info: icon(<><circle cx="12" cy="12" r="8.5" /><path d="M12 11v5M12 8h.01" /></>, 14),
};
