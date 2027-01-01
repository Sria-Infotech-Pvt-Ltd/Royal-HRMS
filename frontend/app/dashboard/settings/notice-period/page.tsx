"use client";

// Settings > Notice Period: the days of notice an employee gives, during probation and after confirmation. A number agreed with one
// employee is on their record (Edit full record > Employment) and replaces the company's number after confirmation.

import { useRouter } from "next/navigation";
import { useFetch } from "@/hooks/useFetch";
import { useT } from "@/hooks/useI18n";
import { API } from "@/lib/api/endpoints";
import NoticeRuleCard, { type NoticeRule } from "./_components/NoticeRuleCard";

export default function NoticePeriodSettingsPage() {
  const router = useRouter();
  const t = useT();
  const { data, error, refetch } = useFetch<NoticeRule>(API.employees.noticeRule);
  return (
    <>
      <div className="page-header">
        <div>
          <div className="page-title">{t("Notice Period")}</div>
          <div className="page-sub">{t("How many days of notice an employee gives, during probation and after confirmation")}</div>
        </div>
        <div className="page-actions">
          <button type="button" className="btn btn-ghost" onClick={() => router.push("/dashboard/settings")}><i className="ti ti-arrow-left" aria-hidden="true" /> {t("Back")}</button>
        </div>
      </div>
      {error && (
        <div className="alert alert-error" role="alert">
          {error} <button type="button" className="btn btn-ghost btn-sm" onClick={refetch}>{t("Try again")}</button>
        </div>
      )}
      {!data && !error && <div className="card" style={{ padding: 24 }}>{t("Loading…")}</div>}
      {data && <NoticeRuleCard key={`${data.probation_notice_days}-${data.confirmed_notice_days}`} rule={data} onSaved={refetch} />}
    </>
  );
}
