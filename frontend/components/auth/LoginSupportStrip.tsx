"use client";

// "How AIRA Supports You": the strip along the bottom of the sign-in page, naming what people can do once signed in. Each tile names only
// what AIRA really has (no benefits, learning, helpdesk or engagement-survey module): "Ask AIRA Assistant" is the voice assistant,
// "Payslips & Payroll" the payroll module, "Documents & Requests" the Document Center and My Requests, "Team & Announcements" the
// team dashboard and announcements. Keep it in step with lib/navConfig.ts.

import { Fragment } from "react";
import { useT } from "@/hooks/useI18n";
import { PRODUCT } from "@/lib/brand";
import {
  ArrowRightIcon, CalendarIcon, DocumentIcon, HeadsetIcon, PeopleIcon, RupeeIcon, TargetIcon,
} from "@/components/auth/LoginIcons";

type IconComponent = (props: { className?: string }) => React.JSX.Element;
type TileKey =
  | "Ask AIRA Assistant" | "Leave & Attendance" | "Payslips & Payroll" | "Goals & Performance" | "Documents & Requests"
  | "Team & Announcements";

const TILES: readonly { key: TileKey; Icon: IconComponent }[] = [
  { key: "Ask AIRA Assistant", Icon: HeadsetIcon },
  { key: "Leave & Attendance", Icon: CalendarIcon },
  { key: "Payslips & Payroll", Icon: RupeeIcon },
  { key: "Goals & Performance", Icon: TargetIcon },
  { key: "Documents & Requests", Icon: DocumentIcon },
  { key: "Team & Announcements", Icon: PeopleIcon },
];

export default function LoginSupportStrip() {
  const t = useT();
  const labels: Record<TileKey, string> = {
    "Ask AIRA Assistant": t("Ask AIRA Assistant"), "Leave & Attendance": t("Leave & Attendance"),
    "Payslips & Payroll": t("Payslips & Payroll"), "Goals & Performance": t("Goals & Performance"),
    "Documents & Requests": t("Documents & Requests"), "Team & Announcements": t("Team & Announcements"),
  };
  // Translated whole, with {product} marking where the highlighted product name goes.
  const heading = t("How {product} Supports You").split("{product}");

  return (
    <section className="login-strip" aria-labelledby="login-strip-heading">
      <h2 id="login-strip-heading" className="login-strip-heading">
        <span>
          {heading.map((part, index) => (
            <Fragment key={index}>{index > 0 && <b>{PRODUCT.name}</b>}{part}</Fragment>
          ))}
        </span>
        <span className="login-strip-arrow" aria-hidden="true"><ArrowRightIcon /></span>
      </h2>
      <ul className="login-strip-tiles">
        {TILES.map(({ key, Icon }) => (
          <li key={key}><Icon /><span>{labels[key]}</span></li>
        ))}
      </ul>
    </section>
  );
}
