"use client";

// My Performance — every employee: own goals (progress updates), feedback received;
// managers also get My Team (team goals, assign goals, give feedback).

import { useState } from "react";
import { API } from "@/lib/api/endpoints";
import { useFetch } from "@/hooks/useFetch";
import { type Feedback, type Goal, type GoalStats, type Page, type Person } from "@/lib/performance";
import {
  FeedbackList, GiveFeedbackModal, GoalDetailModal, GoalFormModal, GoalTable, Pager, ProgressBar, Stat, StatGrid, Table, Td,
  rowStyle,
} from "../performance/_components/PerfUI";

type Tab = "goals" | "feedback" | "team";
interface My { goals: Goal[]; stats: GoalStats; feedback: Feedback[]; has_team: boolean }

export default function MyPerformancePage() {
  const [tab, setTab] = useState<Tab>("goals");
  const [open, setOpen] = useState<string | null>(null);
  const { data, loading, error, refetch } = useFetch<My>(API.performance.my);

  const tabBtn = (id: Tab, icon: string, label: string) => (
    <button className={`tab${tab === id ? " active" : ""}`} onClick={() => setTab(id)}>
      <i className={`ti ${icon}`} style={{ marginRight: 5 }} />{label}
    </button>
  );

  return (
    <div>
      <div className="page-header">
        <div>
          <div className="page-title">My Performance</div>
          <div className="page-sub">Your goals, progress and the feedback you have received.</div>
        </div>
      </div>
      {error && <div className="alert alert-error">{error}</div>}
      {loading && <div className="text-[13px] text-[var(--on-variant)]">Loading…</div>}
      {data && (
        <>
          <StatGrid>
            <Stat label="My goals" value={data.stats.total} icon="ti-target-arrow" />
            <Stat label="Completed" value={`${data.stats.by_status.completed} (${data.stats.completion_percent}%)`} icon="ti-circle-check" tone="var(--success, #16a34a)" />
            <Stat label="Average progress" value={`${Number(data.stats.average_progress)}%`} icon="ti-chart-line" />
            <Stat label="Overdue" value={data.stats.by_status.overdue} icon="ti-alarm" tone="#d97706" />
          </StatGrid>
          <div className="tabs">
            {tabBtn("goals", "ti-target", "My Goals")}
            {tabBtn("feedback", "ti-message-2", "My Feedback")}
            {data.has_team && tabBtn("team", "ti-users", "My Team")}
          </div>
          {tab === "goals" && (
            <div className="card card-body">
              <GoalTable goals={data.goals} onOpen={g => setOpen(g.id)} />
            </div>
          )}
          {tab === "feedback" && <div className="card card-body"><FeedbackList items={data.feedback} /></div>}
          {tab === "team" && data.has_team && <TeamPanel />}
        </>
      )}
      {open && <GoalDetailModal goalId={open} onClose={() => setOpen(null)} onChanged={refetch} />}
    </div>
  );
}

interface Member extends GoalStats { employee: Person }

function TeamPanel() {
  const { data: team, refetch: refetchTeam } = useFetch<{ members: Member[] }>(API.performance.team);
  const [page, setPage] = useState(1);
  const { data: goals, refetch } = useFetch<Page<Goal>>(`${API.performance.goals}?scope=team&page=${page}`);
  const [assigning, setAssigning] = useState(false);
  const [giving, setGiving] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const changed = () => { refetch(); refetchTeam(); };

  return (
    <div style={{ display: "grid", gap: 12 }}>
      <div className="card card-body">
        <div style={{ display: "flex", gap: 10, marginBottom: 12, flexWrap: "wrap", alignItems: "center" }}>
          <div style={{ fontWeight: 600 }}>Team performance</div>
          <div style={{ flex: 1 }} />
          <button className="btn btn-outline" onClick={() => setGiving(true)}><i className="ti ti-message-plus" /> Give Feedback</button>
          <button className="btn btn-filled" onClick={() => setAssigning(true)}><i className="ti ti-plus" /> Assign Goal</button>
        </div>
        <Table head={["Employee", "Goals", "Completed", "Overdue", "Average progress"]}
               empty={team?.members.length ? false : "No team members."}>
          {(team?.members ?? []).map(m => (
            <tr key={m.employee.id} style={rowStyle}>
              <Td><b>{m.employee.name}</b> <span className="text-[11px] text-[var(--on-variant)]">{m.employee.employee_id}</span></Td>
              <Td>{m.total}</Td><Td>{m.by_status.completed}</Td><Td>{m.by_status.overdue}</Td>
              <Td><ProgressBar value={m.average_progress} /></Td>
            </tr>
          ))}
        </Table>
      </div>
      <div className="card card-body">
        <div style={{ fontWeight: 600, marginBottom: 8 }}>Team goals</div>
        {goals && <GoalTable goals={goals.results} showEmployee onOpen={g => setOpen(g.id)} />}
        {goals && <Pager page={goals.page} count={goals.count} size={goals.page_size} onPage={setPage} />}
      </div>
      {assigning && <GoalFormModal onClose={() => setAssigning(false)} onSaved={() => { setAssigning(false); changed(); }} />}
      {giving && <GiveFeedbackModal onClose={() => setGiving(false)} onSaved={() => setGiving(false)} />}
      {open && <GoalDetailModal goalId={open} onClose={() => setOpen(null)} onChanged={changed} />}
    </div>
  );
}
