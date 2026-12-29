"use client";

import { Suspense, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import ConfirmModal from "@/components/ConfirmModal";
import Pagination from "@/components/shared/Pagination";
import { useToast } from "@/components/ToastProvider";
import BirthdayCelebrationCard from "@/components/dashboard/employee/BirthdayCelebrationCard";
import BirthdayCelebrationModal from "@/components/dashboard/employee/BirthdayCelebrationModal";
import { useAnnouncementFeed } from "@/hooks/useAnnouncementFeed";
import { useAnnouncementForm } from "@/hooks/useAnnouncementForm";
import { useAnnouncementListFilters } from "@/hooks/useAnnouncementListFilters";
import { useAnnouncementManage } from "@/hooks/useAnnouncementManage";
import { useCurrentUser } from "@/hooks/useCurrentUser";
import { useBirthdaysToday } from "@/hooks/useEmployeeDashboard";
import { useFetch } from "@/hooks/useFetch";
import { useLinkedAnnouncement } from "@/hooks/useLinkedAnnouncement";
import { useAnyPermission, usePermission } from "@/hooks/usePermission";
import { useT } from "@/hooks/useI18n";
import { API } from "@/lib/api/endpoints";
import type { Announcement, Branch, ManageRow } from "@/types/announcement";
import type { BirthdayEmployee } from "@/types/employeeDashboard";
import type { OrgUnit } from "@/types/orgStructure";
import AnnouncementCard from "./AnnouncementCard";
import AnnouncementDetailModal from "./AnnouncementDetailModal";
import AnnouncementEmptyState from "./AnnouncementEmptyState";
import AnnouncementFormModal from "./AnnouncementFormModal";
import AnnouncementManageTable from "./AnnouncementManageTable";
import AnnouncementSkeleton from "./AnnouncementSkeleton";
import AnnouncementStats from "./AnnouncementStats";
import AnnouncementToolbar from "./AnnouncementToolbar";
import AnnouncementsHeader, { type AnnouncementsView } from "./AnnouncementsHeader";

// useSearchParams (reads ?open=<id>, the link from a bell notification or the dashboard card) requires a Suspense boundary around
// it for the production build - same convention as employees/page.tsx.
export default function AnnouncementsPage() {
  return (
    <Suspense fallback={null}>
      <AnnouncementsPageInner />
    </Suspense>
  );
}

function AnnouncementsPageInner() {
  const t = useT();
  const router = useRouter();
  const { showToast } = useToast();
  const currentUser = useCurrentUser();
  const canPost = usePermission("announcements.create");
  const canManage = useAnyPermission("announcements.create", "announcements.edit");
  // "settings.edit" is this codebase's "org-wide admin" flag: only they may target any branch; other posters are locked to theirs.
  const isOrgWide = usePermission("settings.edit");

  const [view, setView] = useState<AnnouncementsView>("feed");
  const [viewTarget, setViewTarget] = useState<Announcement | null>(null);
  const [archiveTarget, setArchiveTarget] = useState<Announcement | null>(null);
  const [celebrateTarget, setCelebrateTarget] = useState<BirthdayEmployee | null>(null);

  const list = useAnnouncementListFilters();
  const feed = useAnnouncementFeed(list.filters, list.page);
  const manage = useAnnouncementManage(canManage && view === "manage");

  // Dropdown data for the form. OrgUnit has no branch (one company-wide tree), so it is always the full set.
  const unitList = useFetch<{ results: OrgUnit[] }>(canPost ? `${API.orgStructure.units.list}?page_size=200` : null, { cache: true });
  const branchList = useFetch<{ results: Branch[] }>(canPost ? `${API.branches.list}?status=active&page_size=100` : null, { cache: true });
  const branches = branchList.data?.results ?? [];
  const myBranchId = branches.find(branch => branch.branch_name === currentUser?.branch)?.id ?? null;

  const form = useAnnouncementForm({
    isOrgWide, myBranchId,
    onSaved: message => { showToast(message, "success"); list.setPage(1); feed.reload(); manage.refetch(); },
  });

  // A bell notification (or the dashboard card) links here with ?open=<id>: show that announcement, or say it is not available.
  const linked = useLinkedAnnouncement();
  useEffect(() => {
    if (linked.announcement) setViewTarget(linked.announcement);
    else if (linked.unavailable) showToast(t("That announcement is no longer available, or it was not meant for you."), "error");
  }, [linked, t, showToast]);

  const { data: birthdayData } = useBirthdaysToday();
  const todaysBirthdays = birthdayData?.birthdays ?? [];
  const meta = feed.meta;
  const shownTarget = viewTarget ? (meta?.results.find(item => item.id === viewTarget.id) ?? viewTarget) : null;

  async function runRowAction(action: "publish" | "archive" | "delete", id: number) {
    const outcome = await manage.run(action, id);
    if (outcome.message) showToast(outcome.message, outcome.ok ? "success" : "error");
    if (outcome.ok) feed.reload();
  }

  async function editRow(row: ManageRow) {
    const full = await manage.loadForEdit(row.id);
    if (full) form.openEdit(full);
    else showToast(t("That announcement could not be opened. Refresh the list and try again."), "error");
  }

  const goBack = () => (window.history.length > 1 ? router.back() : router.push("/dashboard"));

  return (
    <>
      <AnnouncementsHeader onBack={goBack} canCreate={canPost} onCreate={form.openCreate} canManage={canManage} view={view} onView={setView} />

      {view === "manage" && canManage ? (
        <AnnouncementManageTable
          data={manage.data} loading={manage.loading} error={manage.error} status={manage.status} onStatus={manage.setStatus}
          onPage={manage.setPage} busyId={manage.busyId} onEdit={editRow}
          onPublish={row => runRowAction("publish", row.id)} onArchive={row => runRowAction("archive", row.id)}
          onDelete={row => runRowAction("delete", row.id)}
        />
      ) : (
        <>
          <AnnouncementStats posts={meta?.count ?? 0} pinned={meta?.pinned_count ?? 0} reactions={meta?.total_reactions ?? 0} views={meta?.total_views ?? 0} />
          <AnnouncementToolbar
            searchText={list.searchText} category={list.filters.category} sort={list.filters.sort} pinnedOnly={list.filters.pinnedOnly}
            hasFilters={list.filtersActive} shown={meta ? meta.results.length : null} matching={meta ? (meta.filtered_count ?? meta.count) : null}
            onSearchText={list.changeSearch} onCategory={list.changeCategory} onSort={list.changeSort} onPinnedOnly={list.changePinnedOnly} onClear={list.clear}
          />

          {(list.filters.category === "" || list.filters.category === "celebration") && !list.filtersActive && todaysBirthdays.map(employee => (
            <BirthdayCelebrationCard key={employee.employee_id} employee={employee} onOpen={() => setCelebrateTarget(employee)} />
          ))}

          {feed.error && <div className="alert alert-error mb-16"><i className="ti ti-alert-circle" /> {feed.error}</div>}
          {feed.loading && !meta && <AnnouncementSkeleton />}
          {!feed.loading && meta && meta.results.length === 0 && (
            <AnnouncementEmptyState hasFilters={list.filtersActive} canPost={canPost} onCreate={form.openCreate} onClear={list.clear} />
          )}

          {meta && meta.results.length > 0 && (
            <div className={`ann-cards-list${feed.loading ? " is-loading" : ""}`} aria-busy={feed.loading}>
              {meta.results.map(announcement => (
                <AnnouncementCard key={announcement.id} ann={announcement} onOpen={setViewTarget} onEdit={form.openEdit}
                  onArchive={setArchiveTarget} onToggleReact={feed.toggleReact} />
              ))}
            </div>
          )}

          {meta && (
            <Pagination page={meta.page} totalPages={meta.total_pages} totalCount={meta.filtered_count ?? meta.count}
              pageSize={meta.page_size} itemLabel="posts" onPageChange={list.setPage} />
          )}
        </>
      )}

      <AnnouncementFormModal controller={form} orgUnits={unitList.data?.results ?? []} branches={branches} orgUnitList={unitList} branchList={branchList} isOrgWide={isOrgWide} canEmail={canPost} />

      {shownTarget && (
        <AnnouncementDetailModal
          announcement={shownTarget} isOwn={shownTarget.posted_by === currentUser?.userId}
          onClose={() => setViewTarget(null)} onToggleReact={feed.toggleReact} onRead={feed.markReadLocally}
          onEdit={announcement => { setViewTarget(null); form.openEdit(announcement); }}
          onArchive={announcement => { setViewTarget(null); setArchiveTarget(announcement); }}
        />
      )}

      {archiveTarget && (
        <ConfirmModal
          title={t("Archive announcement")}
          body={t("\"{title}\" will be hidden from employees. It stays here under Archived with its read counts.", { title: archiveTarget.title })}
          confirmLabel={t("Archive")}
          saving={manage.busyId !== null}
          onConfirm={() => { runRowAction("archive", archiveTarget.id).finally(() => setArchiveTarget(null)); }}
          onCancel={() => setArchiveTarget(null)}
        />
      )}

      {celebrateTarget && <BirthdayCelebrationModal employee={celebrateTarget} onClose={() => setCelebrateTarget(null)} />}
    </>
  );
}
