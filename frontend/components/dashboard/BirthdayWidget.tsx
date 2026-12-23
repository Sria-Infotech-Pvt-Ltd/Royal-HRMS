"use client";

import { useEffect, useState } from "react";
import { useT } from "@/hooks/useI18n";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import HolderAvatar from "@/app/dashboard/org-chart/_components/HolderAvatar";
import { SendWishModal, type SendWishTarget } from "./SendWishModal";
import { SendAllBirthdayModal } from "./SendAllBirthdayModal";

export interface BirthdayEntry {
  employee_id:   string;
  name:          string;
  profile_photo_url?: string | null;
  department:    string;
  designation:   string;
  date_of_birth: string;
  days_until:    number;
}

function getAge(dob: string): number {
  const d = new Date(dob);
  const today = new Date();
  let age = today.getFullYear() - d.getFullYear();
  if (today.getMonth() < d.getMonth() || (today.getMonth() === d.getMonth() && today.getDate() < d.getDate())) age--;
  return age;
}

function EntryRow({
  entry,
  isToday,
  sentIds,
  onOpenModal,
}: {
  entry:       BirthdayEntry;
  isToday:     boolean;
  sentIds:     Set<string>;
  onOpenModal: (target: SendWishTarget) => void;
}) {
  const t = useT();
  const alreadySent = sentIds.has(entry.employee_id);

  return (
    <div style={{
      display: "flex", alignItems: "center", gap: 12,
      padding: "12px 20px",
      borderBottom: "1px solid var(--bg-high)",
      background: isToday ? "rgba(229,62,62,0.03)" : "transparent",
    }}>
      {/* Today keeps the cake badge unless the person has a photo; everyone else shows their photo or initials. */}
      {isToday && !entry.profile_photo_url ? (
        <div style={{
          width: 36, height: 36, borderRadius: "50%", background: "#e53e3e", color: "#fff",
          display: "flex", alignItems: "center", justifyContent: "center", fontSize: 18, fontWeight: 600, flexShrink: 0,
        }}>
          🎂
        </div>
      ) : (
        <HolderAvatar name={entry.name} photoUrl={entry.profile_photo_url} style={{
          width: 36, height: 36, borderRadius: "50%", background: isToday ? "#e53e3e" : "var(--primary)", color: "#fff",
          display: "flex", alignItems: "center", justifyContent: "center", fontSize: 12, fontWeight: 600, flexShrink: 0,
        }} />
      )}

      <div style={{ flex: 1, minWidth: 0 }}>
        <div style={{ fontSize: 13, fontWeight: 600, color: "var(--on-bg)" }}>{entry.name}</div>
        <div style={{ fontSize: 11, color: "var(--on-variant)" }}>
          {entry.designation} · {entry.department}
          {isToday
            ? ` · ${t("Turning {age}", { age: getAge(entry.date_of_birth) })}`
            : ` · ${entry.days_until === 1 ? t("In {count} day", { count: entry.days_until }) : t("In {count} days", { count: entry.days_until })}`}
        </div>
      </div>

      <div style={{ flexShrink: 0 }}>
        <button
          className="btn btn-outline btn-sm"
          suppressHydrationWarning
          style={alreadySent
            ? {}
            : isToday ? { borderColor: "#e53e3e", color: "#e53e3e" } : {}}
          onClick={() => onOpenModal({
            employeeId:   entry.employee_id,
            employeeName: entry.name,
            department:   entry.department,
            designation:  entry.designation,
            preferredKey: "birthday",
          })}
        >
          <i className={`ti ${alreadySent ? "ti-send" : "ti-cake"}`} />
          {alreadySent ? t("Resend") : t("Send Wish")}
        </button>
      </div>
    </div>
  );
}

export default function BirthdayWidget() {
  const t = useT();
  const [data,    setData]    = useState<{ today: BirthdayEntry[]; upcoming: BirthdayEntry[] } | null>(null);
  const [loading, setLoading] = useState(true);
  const [sentIds,     setSentIds]     = useState<Set<string>>(new Set());
  const [modal,       setModal]       = useState<SendWishTarget | null>(null);
  const [showSendAll, setShowSendAll] = useState(false);

  useEffect(() => {
    clientApi
      .get<{ success: boolean; data: { today: BirthdayEntry[]; upcoming: BirthdayEntry[] } }>(API.hrms.birthdays)
      .then(res => setData(res.data?.data ?? { today: [], upcoming: [] }))
      .catch(() => setData({ today: [], upcoming: [] }))
      .finally(() => setLoading(false));
  }, []);

  function markSent(id: string) {
    setSentIds(s => new Set([...s, id]));
  }

  const todayList    = data?.today    ?? [];
  const upcomingList = data?.upcoming ?? [];

  return (
    <>
      {/* Today's Birthdays */}
      <div className="card mb-16">
        <div className="card-header">
          <div className="card-title"><i className="ti ti-cake" /> {t("Today's Birthdays")}</div>
          {!loading && todayList.length > 0 && (
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <span className="badge" style={{ background: "rgba(229,62,62,0.12)", color: "#e53e3e" }}>
                {t("{count} today", { count: todayList.length })}
              </span>
              <button
                className="btn btn-outline btn-sm"
                style={{ borderColor: "#e53e3e", color: "#e53e3e" }}
                onClick={() => setShowSendAll(true)}
                suppressHydrationWarning
              >
                <i className="ti ti-confetti" /> {t("Send All")}
              </button>
            </div>
          )}
        </div>

        {loading ? (
          <div style={{ padding: "20px", display: "flex", alignItems: "center", justifyContent: "center", gap: 8, fontSize: 13, color: "var(--on-variant)" }}>
            <i className="ti ti-loader-2 spin" style={{ color: "var(--primary)" }} /> {t("Loading…")}
          </div>
        ) : todayList.length === 0 ? (
          <div style={{ padding: "20px", textAlign: "center", fontSize: 13, color: "var(--on-variant)" }}>
            <i className="ti ti-cake" style={{ fontSize: 24, display: "block", marginBottom: 6, opacity: 0.3 }} />
            {t("No birthdays today")}
          </div>
        ) : (
          <div style={{ padding: 0 }}>
            {todayList.map(entry => (
              <EntryRow key={entry.employee_id} entry={entry} isToday sentIds={sentIds} onOpenModal={setModal} />
            ))}
          </div>
        )}
      </div>

      {/* Upcoming Birthdays */}
      <div className="card mb-16">
        <div className="card-header">
          <div className="card-title"><i className="ti ti-confetti" /> {t("Upcoming Birthdays")}</div>
          {!loading && upcomingList.length > 0 && (
            <span className="badge badge-primary">{t("{count} upcoming", { count: upcomingList.length })}</span>
          )}
        </div>

        {loading ? (
          <div style={{ padding: "20px", display: "flex", alignItems: "center", justifyContent: "center", gap: 8, fontSize: 13, color: "var(--on-variant)" }}>
            <i className="ti ti-loader-2 spin" style={{ color: "var(--primary)" }} /> {t("Loading…")}
          </div>
        ) : upcomingList.length === 0 ? (
          <div style={{ padding: "20px", textAlign: "center", fontSize: 13, color: "var(--on-variant)" }}>
            <i className="ti ti-calendar-event" style={{ fontSize: 24, display: "block", marginBottom: 6, opacity: 0.3 }} />
            {t("No upcoming birthdays in the next 30 days")}
          </div>
        ) : (
          <div style={{ padding: 0 }}>
            {upcomingList.map(entry => (
              <EntryRow key={entry.employee_id} entry={entry} isToday={false} sentIds={sentIds} onOpenModal={setModal} />
            ))}
          </div>
        )}
      </div>

      {/* Wish modal */}
      {modal && (
        <SendWishModal
          {...modal}
          onClose={() => setModal(null)}
          onSent={() => {
            markSent(modal.employeeId);
            setModal(null);
          }}
        />
      )}

      {/* Send All modal */}
      {showSendAll && (
        <SendAllBirthdayModal
          entries={todayList}
          onClose={() => setShowSendAll(false)}
          onAllSent={ids => {
            setSentIds(s => new Set([...s, ...ids]));
            setShowSendAll(false);
          }}
        />
      )}
    </>
  );
}
