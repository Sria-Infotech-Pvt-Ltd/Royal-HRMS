"use client";

// The small markers on an announcement card and detail view: "Unread" while it is meant for the viewer and not opened yet, and
// the priority when it is Important or Urgent (Normal shows nothing).

import { useT } from "@/hooks/useI18n";
import { PRIORITY_CHIP, PRIORITY_LABEL } from "@/lib/announcementLifecycle";
import type { AnnouncementPriority } from "@/types/announcement";

interface Props {
  isRead?:   boolean;
  priority?: AnnouncementPriority;
}

export default function AnnouncementMarkers({ isRead, priority }: Props) {
  const t = useT();
  return (
    <>
      {isRead === false && (
        <span className="chip brand" data-testid="unread-marker">
          <i className="ti ti-point-filled" aria-hidden="true" /> {t("Unread")}
        </span>
      )}
      {priority && priority !== "normal" && (
        <span className={`chip ${PRIORITY_CHIP[priority]}`}>
          <i className={`ti ${priority === "urgent" ? "ti-alert-octagon" : "ti-alert-triangle"}`} aria-hidden="true" /> {t(PRIORITY_LABEL[priority])}
        </span>
      )}
    </>
  );
}
