"use client";

// From where to where: the position and department before, an arrow, and the position and department asked for.

import { useT } from "@/hooks/useI18n";

interface Props {
  from: string;
  fromDepartment: string;
  to: string;
  toDepartment: string;
}

export default function PositionMove({ from, fromDepartment, to, toDepartment }: Props) {
  const t = useT();
  return (
    <div className="pcr-move">
      <div><small>{t("Current position")}</small><div className="pcr-main">{from || "—"}</div><div className="pcr-sub">{fromDepartment || "—"}</div></div>
      <i className="ti ti-arrow-right" aria-hidden />
      <div className="is-new"><small>{t("New position")}</small><div className="pcr-main">{to || "—"}</div><div className="pcr-sub">{toDepartment || "—"}</div></div>
    </div>
  );
}
