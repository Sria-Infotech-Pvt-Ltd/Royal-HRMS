"use client";

// "My team": the people a reporting manager may request a position change for, each with the button that opens the request form. While
// a request is on its way, the button opens that request instead; a saved draft is continued.

import LoadingState from "@/components/LoadingState";
import PositionChangeStatusChip from "@/components/positionChange/PositionChangeStatusChip";
import Pagination from "@/components/shared/Pagination";
import { useT } from "@/hooks/useI18n";
import type { PositionChangeTeam } from "@/hooks/usePositionChangeTeam";
import { POSITION_CHANGE_TEAM_PAGE_SIZE } from "@/lib/positionChange";
import type { PositionChangeTeamMember } from "@/types/positionChange";

const COLUMNS = ["Employee", "Current position", "Department", "Status", "Actions"];

interface Props {
  team: PositionChangeTeam;
  onChangePosition: (employeeCode: string) => void;
  onOpenRequest: (requestId: string) => void;
}

export default function PositionChangeTeamPanel({ team, onChangePosition, onOpenRequest }: Props) {
  const t = useT();
  const page = team.list.data;
  const searchLabel = t("Search by name or employee ID");
  const isSearchUseful = team.search !== "" || (page !== null && page.total_pages > 1);

  return (
    <section className="panel" aria-label={t("My team")}>
      <div className="panel-h">
        <h2>{t("My team")}{page && <span className="cnt">{page.count}</span>}</h2>
        {isSearchUseful && (
          <input type="search" className="finput pcr-team-search" placeholder={searchLabel} aria-label={searchLabel} value={team.search}
            onChange={event => team.setSearch(event.target.value)} autoComplete="off" />
        )}
      </div>
      <TeamRows team={team} onChangePosition={onChangePosition} onOpenRequest={onOpenRequest} />
      {page && page.total_pages > 1 && (
        <Pagination page={page.page} totalPages={page.total_pages} totalCount={page.count} pageSize={POSITION_CHANGE_TEAM_PAGE_SIZE}
          itemLabel="employees" onPageChange={team.setPage} />
      )}
    </section>
  );
}

function TeamRows({ team, onChangePosition, onOpenRequest }: Props) {
  const t = useT();
  const { data, loading, error, refetch } = team.list;
  if (loading && !data) return <div className="tbl-wrap"><LoadingState /></div>;
  if (error) {
    return (
      <div className="tbl-wrap pcr-note">
        <p role="alert" style={{ color: "var(--crit)" }}>{t(error)}</p>
        <button type="button" className="rvbtn" onClick={refetch}>{t("Retry")}</button>
      </div>
    );
  }
  if (!data || data.results.length === 0) {
    return (
      <div className="tbl-wrap pcr-note">
        <p role="status">{team.search.trim() ? t("No employees found.") : t("No employees report to you. HR sets the reporting manager on the employee record.")}</p>
      </div>
    );
  }
  return (
    <div className="tbl-wrap" role="table" aria-label={t("My team")}>
      <div className="tbl-h grid-cols-pcr-team" role="row">{COLUMNS.map(label => <div key={label} role="columnheader">{t(label)}</div>)}</div>
      <div className="rows" role="rowgroup">
        {data.results.map(member => <MemberRow key={member.id} member={member} onChangePosition={onChangePosition} onOpenRequest={onOpenRequest} />)}
      </div>
    </div>
  );
}

function MemberRow({ member, onChangePosition, onOpenRequest }: { member: PositionChangeTeamMember } & Omit<Props, "team">) {
  const t = useT();
  const open = member.open_request;
  return (
    <div className="tr grid-cols-pcr-team" role="row">
      <div role="cell" data-label={t("Employee")}><div className="pcr-main">{member.name}</div><div className="pcr-sub">{member.employee_id}</div></div>
      <div role="cell" data-label={t("Current position")}>{member.current_position || "—"}</div>
      <div role="cell" data-label={t("Department")}>{member.department || "—"}</div>
      <div role="cell" data-label={t("Status")}>
        {open && <PositionChangeStatusChip status={open.status} isScheduled={open.is_scheduled} effectiveDate={open.effective_date} />}
        {!open && (member.has_draft ? <PositionChangeStatusChip status="draft" /> : "—")}
      </div>
      <div role="cell" className="pcr-actions">
        {open
          ? <button className="rvbtn" type="button" onClick={() => onOpenRequest(open.id)} aria-label={t("View request of {name}", { name: member.name })}>{t("View")}</button>
          : (
            <button className="rvbtn pri" type="button" onClick={() => onChangePosition(member.employee_id)} aria-label={`${member.has_draft ? t("Resume draft") : t("Change position")}: ${member.name}`}>
              <i className="ti ti-replace" aria-hidden /> {member.has_draft ? t("Resume draft") : t("Change position")}
            </button>
          )}
      </div>
    </div>
  );
}
