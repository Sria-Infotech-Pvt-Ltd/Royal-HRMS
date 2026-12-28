"use client";

// An employee's name and code in a list, linking to their full employee record. `?open=` opens the record drawer on the
// directory; /dashboard/employees/<id> would show their read-only workspace instead. Without employees.view the page and its
// API refuse the reader, so they see plain text rather than a link that bounces them.

import Link from "next/link";
import { useT } from "@/hooks/useI18n";
import { usePermission } from "@/hooks/usePermission";

interface Props {
  name: string;
  /** The current employee code (employee_id): what the employee record API looks people up by. It does not accept the uuid. */
  code: string;
}

export default function EmployeeProfileLink({ name, code }: Props) {
  const t = useT();
  const canOpen = usePermission("employees.view");

  if (!canOpen || !code) {
    return (
      <>
        <div style={{ fontWeight: 600, color: "var(--on-bg)" }}>{name}</div>
        <div style={{ fontSize: 11, color: "var(--on-variant)" }}>{code}</div>
      </>
    );
  }
  return (
    <Link href={`/dashboard/employees?open=${encodeURIComponent(code)}`} title={t("Open profile")} className="group" style={{ display: "inline-block", color: "inherit", textDecoration: "none" }}>
      <div className="group-hover:underline" style={{ fontWeight: 600, color: "var(--on-bg)" }}>{name}</div>
      <div style={{ fontSize: 11, color: "var(--on-variant)" }}>{code}</div>
    </Link>
  );
}
