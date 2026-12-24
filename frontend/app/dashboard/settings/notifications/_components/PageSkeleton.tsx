"use client";

import { useT } from "@/hooks/useI18n";

export default function PageSkeleton() {
  const t = useT();
  return (
    <div role="status" aria-label={t("Loading notification settings…")} className="nt-list">
      {[0, 1, 2, 3].map(index => <div key={index} className="nt-skel" />)}
    </div>
  );
}
