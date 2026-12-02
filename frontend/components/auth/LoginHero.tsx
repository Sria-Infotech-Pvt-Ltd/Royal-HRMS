"use client";

// The left side of the sign-in page: the company logo, "{name} Employee Portal" with its promise, the team photo, what the portal
// covers, and the mission line. Decorative for the sign-in itself, so it is hidden on phones (the form comes first there). The headline
// is a <p>, not a heading: the form's welcome is the page's only <h1>. The company name and logo come from Company Info, never the code.
// public/login-portal-team.jpg is an illustrative, AI-generated image supplied with the approved design (not a photo of real employees).
// Replacing it with a photo of real staff needs their prior written consent (DPDP Act 2023, s.6). Present it as illustrative, never as
// the company's own staff. The module tiles name only what AIRA actually has (no learning or benefits module: "Goals & Growth" is the
// workspace Growth tab, "Payroll & Payslips" the payroll module); keep them in step with lib/navConfig.ts.

import Image from "next/image";
import { useT } from "@/hooks/useI18n";
import { BookIcon, CalendarIcon, GrowthIcon, HandshakeIcon, RupeeIcon, UserGroupIcon } from "@/components/auth/LoginIcons";

interface LoginHeroProps {
  brandName: string;
  /** Company Info > Trade name (e.g. "SRIA"); without it the portal is just "Employee Portal". */
  portalName: string | null;
  brandLogo: string | null;
}

type ModuleKey = "My Profile" | "Leave & Attendance" | "Payroll & Payslips" | "Goals & Growth" | "Engagement" | "People & Performance";

const MODULES: readonly { key: ModuleKey; Icon: (props: { className?: string }) => React.JSX.Element }[] = [
  { key: "My Profile", Icon: UserGroupIcon },
  { key: "Leave & Attendance", Icon: CalendarIcon },
  { key: "Payroll & Payslips", Icon: RupeeIcon },
  { key: "Goals & Growth", Icon: BookIcon },
  { key: "Engagement", Icon: HandshakeIcon },
  { key: "People & Performance", Icon: GrowthIcon },
];

export default function LoginHero({ brandName, portalName, brandLogo }: LoginHeroProps) {
  const t = useT();
  const moduleLabels: Record<ModuleKey, string> = {
    "My Profile": t("My Profile"), "Leave & Attendance": t("Leave & Attendance"), "Payroll & Payslips": t("Payroll & Payslips"),
    "Goals & Growth": t("Goals & Growth"), "Engagement": t("Engagement"), "People & Performance": t("People & Performance"),
  };

  return (
    <div className="login-hero">
      {/* Kept at its own shape and anchored right (not stretched to fill), so the whole team stays in view at any width. */}
      <Image src="/login-portal-team.jpg" alt="" width={635} height={760} sizes="(max-width: 1100px) 50vw, 760px" className="login-hero-img" />
      <div className="login-hero-veil" aria-hidden="true" />

      <div className="login-hero-top">
        {brandLogo && (
          // eslint-disable-next-line @next/next/no-img-element -- the company logo is an admin-uploaded URL of unknown size and host
          <img src={brandLogo} alt={brandName} className="login-hero-logo" width={150} height={64} />
        )}
      </div>

      <div className="login-hero-copy">
        <p className="login-hero-title">
          {portalName && <>{portalName}<br /></>}
          {t("Employee")} <span>{t("Portal")}</span>
        </p>
        <p className="login-hero-tagline">{t("Connect · Collaborate · Grow Together")}</p>
        <div className="login-hero-bar" aria-hidden="true" />
        <p className="login-hero-lead">
          {t("A unified space for our people to work, learn, engage and grow together at {name}.", { name: portalName ?? brandName })}
        </p>
      </div>

      <div className="login-hero-bottom">
        <ul className="login-hero-modules" aria-label={t("What you can do here")}>
          {MODULES.map(({ key, Icon }) => (
            <li key={key}><Icon /><span>{moduleLabels[key]}</span></li>
          ))}
        </ul>
        <p className="login-hero-mission">
          <span className="login-hero-mission-pill">{t("Our Mission")}</span>
          <span>{t("Empowering people, delivering value and creating a future-ready workplace together.")}</span>
        </p>
      </div>
    </div>
  );
}
