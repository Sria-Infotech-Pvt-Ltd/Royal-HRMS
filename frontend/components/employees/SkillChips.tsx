"use client";

// Read-only list of skills as chips (employee record, review steps). Primary skills use the brand chip, secondary ones the
// neutral chip, so the two lists read apart at a glance.

import { useT } from "@/hooks/useI18n";

interface Props {
  skills: string[] | undefined | null;
  kind: "primary" | "secondary";
}

export default function SkillChips({ skills, kind }: Props) {
  const t = useT();
  if (!skills || skills.length === 0) return <span style={{ color: "var(--faint)", fontWeight: 500 }}>{t("None added")}</span>;
  return (
    <span style={{ display: "inline-flex", flexWrap: "wrap", gap: 6, justifyContent: "flex-end" }}>
      {skills.map(skill => (
        <span key={skill} className={kind === "primary" ? "chip brand" : "chip"}>{skill}</span>
      ))}
    </span>
  );
}
