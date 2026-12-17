"use client";

import { useT } from "@/hooks/useI18n";

export type EmailTemplatesTab = "templates" | "design";

interface Props {
  tab: EmailTemplatesTab;
  onChange: (tab: EmailTemplatesTab) => void;
}

/** Templates and Email Design are one place: the wording of each email, and how every email looks. */
export default function EmailTemplatesTabs({ tab, onChange }: Props) {
  const t = useT();
  const tabs: { id: EmailTemplatesTab; label: string }[] = [
    { id: "templates", label: t("Templates") },
    { id: "design", label: t("Email Design") },
  ];
  return (
    <div role="tablist" style={{ display: "flex", gap: 4, marginBottom: 18, borderBottom: "1px solid var(--outline-v)" }}>
      {tabs.map(item => (
        <button
          key={item.id} role="tab" aria-selected={tab === item.id} type="button" onClick={() => onChange(item.id)}
          style={{
            padding: "8px 16px", fontSize: 13, fontWeight: 600, background: "none", border: "none", cursor: "pointer",
            color: tab === item.id ? "var(--primary)" : "var(--on-variant)",
            borderBottom: tab === item.id ? "2px solid var(--primary)" : "2px solid transparent", marginBottom: -1,
          }}
        >
          {item.label}
        </button>
      ))}
    </div>
  );
}
