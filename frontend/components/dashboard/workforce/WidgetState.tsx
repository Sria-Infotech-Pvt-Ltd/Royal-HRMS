"use client";

// The loading, refused, failed and empty states every Workforce dashboard widget shares, so they all look and read the same.

import type { ReactNode } from "react";
import { Skel } from "@/components/dashboard/WorkforceWidgets";
import { useT } from "@/hooks/useI18n";

interface Props {
  loading: boolean;
  /** HTTP status of a failed request; 403 means the viewer may not see this data. */
  status: number | null;
  error: string | null;
  isEmpty: boolean;
  emptyText: string;
  onRetry: () => void;
  children: ReactNode;
}

export default function WidgetState({ loading, status, error, isEmpty, emptyText, onRetry, children }: Props) {
  const t = useT();
  if (loading) {
    return <div className="wfx-state" aria-busy="true">{[92, 76, 84].map(width => <Skel key={width} w={`${width}%`} h={14} />)}</div>;
  }
  if (status === 403) return <p className="wfx-state wfx-muted">{t("You don't have access to this information.")}</p>;
  if (error) {
    return (
      <p className="wfx-state wfx-muted">
        {t("Couldn't load this right now.")} <button type="button" className="wf-link" onClick={onRetry}>{t("Retry")}</button>
      </p>
    );
  }
  if (isEmpty) return <p className="wfx-state wfx-muted">{emptyText}</p>;
  return <>{children}</>;
}
