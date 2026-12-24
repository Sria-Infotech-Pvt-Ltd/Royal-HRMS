"use client";

// The employee's "finish these before you can mark attendance" card. In block mode it says attendance is paused (or from when);
// in warn mode it is a reminder. It renders nothing when there is nothing left to do.
import Link from "next/link";
import { useState } from "react";
import { useT } from "@/hooks/useI18n";
import { useToast } from "@/components/ToastProvider";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { useMyAttendanceRequirements } from "@/hooks/useMyAttendanceRequirements";
import { formatDate } from "@/lib/formatDate";
import type { MyRequirement } from "@/types/attendanceRequirements";

function dueNote(item: MyRequirement, t: ReturnType<typeof useT>): string {
  if (item.mode === "block") {
    return item.blockFrom ? t("Clock-in is paused from {date}", { date: formatDate(item.blockFrom) }) : t("Clock-in is paused until you finish this");
  }
  return item.deadline ? t("Finish by {date}", { date: formatDate(item.deadline) }) : "";
}

function Row({ item, onConfirmed }: { item: MyRequirement; onConfirmed: () => void }) {
  const t = useT();
  const { showToast } = useToast();
  const [isConfirming, setIsConfirming] = useState(false);

  async function confirm() {
    setIsConfirming(true);
    try {
      await clientApi.post(API.attendance.requirements.confirm(item.key), {});
      onConfirmed();
    } catch (err: unknown) {
      showToast((err as { message?: string })?.message ?? t("Could not save the requirement. Please try again."), "error");
    } finally {
      setIsConfirming(false);
    }
  }

  const note = item.isMet ? "" : dueNote(item, t);
  return (
    <li style={{ display: "flex", alignItems: "center", gap: 10, padding: "8px 0", borderTop: "1px solid var(--outline-v)" }}>
      <i
        className={`ti ${item.isMet || item.isWaived ? "ti-circle-check" : "ti-circle"}`} aria-hidden="true"
        style={{ fontSize: 20, color: item.isMet || item.isWaived ? "var(--success)" : item.isBlocking ? "var(--error)" : "var(--warn)" }}
      />
      <div style={{ flex: 1, minWidth: 0 }}>
        <div style={{ fontSize: 13.5, fontWeight: 600 }}>{item.label}</div>
        {item.isConfirmable && item.statement && !item.isMet && <div style={{ fontSize: 12.5, margin: "2px 0" }}>{item.statement}</div>}
        {note && <div style={{ fontSize: 12, color: item.isBlocking ? "var(--error)" : "var(--on-variant)" }}>{note}</div>}
      </div>
      {item.isMet || item.isWaived
        ? <span style={{ fontSize: 12, color: "var(--success)", fontWeight: 600 }}>{t("Done")}</span>
        : item.isConfirmable
          ? <button type="button" className="btn btn-filled" disabled={isConfirming} onClick={() => void confirm()} style={{ padding: "6px 14px", fontSize: 12.5 }}>{isConfirming ? t("Saving…") : t("I confirm")}</button>
          : <Link className="btn btn-filled" href={item.fixUrl} style={{ padding: "6px 14px", fontSize: 12.5 }}>{t("Finish this")}</Link>}
    </li>
  );
}

export default function RequirementsChecklist() {
  const t = useT();
  const { items, todo, isBlocked, refetch } = useMyAttendanceRequirements();
  if (todo.length === 0) return null;
  const shown = items.filter(item => item.mode !== "off");
  const title = isBlocked
    ? t("Things to finish before you can mark attendance ({count})", { count: todo.length })
    : t("Please finish these ({count})", { count: todo.length });

  return (
    <section
      className="card" aria-label={title} role={isBlocked ? "alert" : "region"}
      style={{ marginBottom: 16, borderLeft: `4px solid ${isBlocked ? "var(--error)" : "var(--warn)"}` }}
    >
      <div className="card-header">
        <div className="card-title"><i className={`ti ${isBlocked ? "ti-lock" : "ti-alert-triangle"}`} aria-hidden="true" /> {title}</div>
      </div>
      {isBlocked && <p style={{ margin: "0 20px", fontSize: 12.5, color: "var(--on-variant)" }}>{t("Clock-in is paused until you finish these. If you worked today, ask your manager or HR to add your time through an attendance correction.")}</p>}
      <ul className="card-body" style={{ listStyle: "none", margin: 0, paddingTop: 0 }}>
        {shown.map(item => <Row key={item.key} item={item} onConfirmed={refetch} />)}
      </ul>
    </section>
  );
}
