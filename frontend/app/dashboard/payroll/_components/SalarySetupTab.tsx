"use client";

import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import Modal from "@/components/Modal";
import { useFetch } from "@/hooks/useFetch";
import { usePermission } from "@/hooks/usePermission";
import SalaryStructureImportModal from "@/app/dashboard/settings/payroll-config/_components/SalaryStructureImportModal";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { messageArea, quickCheck, toInputs, type MessageArea } from "@/lib/salaryComponents";
import type {
  EmployeeSalaryConfig, SalaryComponentInput, SalaryPreview, SalaryStructureListItem,
} from "@/types/payroll";
import SalaryComponentsEditor, { RevisionComparison, SalarySummary } from "./SalaryComponentsEditor";
import CorrectEffectiveDateModal from "./CorrectEffectiveDateModal";

interface Employee { id: string; uuid: string; full_name: string; employee_id: string; department: string; branch: string; }
/** One Salary Setup row: the employee and their current salary revision (null = no CTC). */
interface SetupRow extends Employee { config: EmployeeSalaryConfig | null; }
/** GET /payroll/employee-salary/?scope=employees — list, counts and branch options from one filtered set. */
interface SetupPage {
  results: SetupRow[]; count: number; page: number; page_size: number; total_pages: number;
  summary: { total: number; configured: number; missing: number };
  branch_options: string[];
}

interface SalaryModalState {
  employee: Employee;
  current: EmployeeSalaryConfig | null;
  annual_ctc: string;
  salary_structure: string;
  effective_from: string;
  /** Statutory eligibility: null = follow branch / state policy, false = not deducted. */
  pf_eligible: boolean | null;
  esi_eligible: boolean | null;
  pt_applicable: boolean | null;
  /** null until the template has loaded; then this employee's own component list. */
  components: SalaryComponentInput[] | null;
}

function apiErrors(err: unknown, fallback: string): string[] {
  const data = (err as { response?: { data?: { message?: string; data?: { errors?: string[] } } } })?.response?.data;
  return data?.data?.errors?.length ? data.data.errors : [data?.message ?? fallback];
}

// Small muted helper text under fields / tables.
const HELP: CSSProperties = { fontSize: 11.5, color: "var(--on-variant)", lineHeight: 1.4 };

const fmt = (n: number | string) =>
  `₹${Number(n).toLocaleString("en-IN", { minimumFractionDigits: 0 })}`;

export default function SalarySetupTab() {
  const { data: structures } = useFetch<SalaryStructureListItem[]>(API.payroll.structures);

  const [modal, setModal] = useState<SalaryModalState | null>(null);
  const [saving, setSaving] = useState(false);
  const [preview, setPreview] = useState<SalaryPreview | null>(null);
  const [previewing, setPreviewing] = useState(false);
  const [formErrors, setFormErrors] = useState<string[]>([]);
  const previewSeq = useRef(0);
  const [msg, setMsg] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");          // search sent to the server (debounced)
  const [branch, setBranch] = useState("");        // "" = all branches in the user's payroll scope
  const [page, setPage] = useState(1);
  const [showImport, setShowImport] = useState(false);
  const canEdit = usePermission("payroll.edit");
  // Correct a wrongly chosen effective date of the current revision (shared dialog).
  const [fixDate, setFixDate] = useState<{ employee: Employee; config: EmployeeSalaryConfig } | null>(null);

  useEffect(() => {
    const t = setTimeout(() => { setQuery(search.trim()); setPage(1); }, 300);
    return () => clearTimeout(t);
  }, [search]);
  const params = new URLSearchParams({ scope: "employees", page: String(page), page_size: "50" });
  if (branch) params.set("branch", branch);
  if (query) params.set("search", query);
  // One filtered set from the server for the list, the cards and the warning,
  // in the user's payroll scope; refetched after every assign / correct / import.
  const { data: setup, loading: salaryLoading, error: setupError, refetch: refetchSalaries } =
    useFetch<SetupPage>(`${API.payroll.employeeSalary}?${params.toString()}`);

  const rows = setup?.results ?? [];
  const configById = new Map(rows.filter(r => r.config).map(r => [r.uuid, r.config as EmployeeSalaryConfig]));
  const withCTC    = rows.filter(r => r.config);
  const withoutCTC = rows.filter(r => !r.config);
  const summary = setup?.summary ?? { total: 0, configured: 0, missing: 0 };
  const branchOptions = setup?.branch_options ?? [];

  function openModal(employee: Employee) {
    const current = configById.get(employee.uuid) ?? null;
    setModal({
      employee,
      current,
      annual_ctc: current ? String(current.annual_ctc) : "",
      salary_structure: current?.salary_structure ?? "",
      // A revision can't start before the current one or inside paid payroll; today is the usual choice.
      effective_from: new Date().toISOString().split("T")[0],
      // Start from the employee's current saved amounts (e.g. imported); older revisions
      // without saved components (and new assignments) start from the structure template.
      components: current?.components?.length
        ? toInputs([...current.components].sort((a, b) => a.order - b.order))
        : null,
      pf_eligible: current?.pf_eligible ?? null,
      esi_eligible: current?.esi_eligible ?? null,
      pt_applicable: current?.pt_applicable ?? null,
    });
    setPreview(null);
    setFormErrors([]);
  }

  // Server preview (dry run): with components = null it returns the template
  // (employee pick → branch → company default) to start from; otherwise it
  // recalculates this employee's edited list. Nothing is saved.
  async function loadPreview(m: SalaryModalState) {
    if (!m.annual_ctc || Number(m.annual_ctc) <= 0 || !m.effective_from) { setPreview(null); return; }
    if (m.components && quickCheck(m.components).length) return;
    const seq = ++previewSeq.current;
    setPreviewing(true);
    try {
      const { data } = await clientApi.post(API.payroll.employeeSalary, {
        employee: m.employee.uuid,
        annual_ctc: m.annual_ctc,
        salary_structure: m.salary_structure || null,
        effective_from: m.effective_from,
        ...(m.components ? { components: m.components } : {}),
        dry_run: true,
      });
      if (seq !== previewSeq.current) return;          // a newer preview is on its way
      const result = data.data as SalaryPreview;
      setPreview(result);
      setFormErrors([]);
      if (!m.components) setModal(cur => (cur && cur.employee.uuid === m.employee.uuid ? { ...cur, components: toInputs(result.components) } : cur));
    } catch (err) {
      if (seq === previewSeq.current) setFormErrors(apiErrors(err, "Could not calculate the breakdown."));
    } finally {
      if (seq === previewSeq.current) setPreviewing(false);
    }
  }

  // Recalculate shortly after any change to CTC, date, structure or components.
  const previewKey = modal ? JSON.stringify([modal.employee.uuid, modal.annual_ctc, modal.effective_from,
    modal.salary_structure, modal.components]) : "";
  useEffect(() => {
    if (!modal) return;
    const t = setTimeout(() => { void loadPreview(modal); }, 400);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [previewKey]);

  function changeStructure(value: string) {
    // A different structure means a different starting template.
    setModal(m => (m ? { ...m, salary_structure: value, components: null } : m));
  }

  function flash(text: string) {
    setMsg(text);
    setTimeout(() => setMsg(null), 3000);
  }

  async function save() {
    if (!modal || !modal.annual_ctc) return;
    const local = modal.components ? quickCheck(modal.components) : [];
    if (local.length) { setFormErrors(local); return; }
    setSaving(true);
    try {
      await clientApi.post(API.payroll.employeeSalary, {
        employee: modal.employee.uuid,
        annual_ctc: modal.annual_ctc,
        salary_structure: modal.salary_structure || null,
        effective_from: modal.effective_from,
        ...(modal.components ? { components: modal.components } : {}),
        pf_eligible: modal.pf_eligible,
        esi_eligible: modal.esi_eligible,
        pt_applicable: modal.pt_applicable,
      });
      setModal(null);
      setPreview(null);
      refetchSalaries();
      flash("Salary config saved.");
    } catch (err) {
      setFormErrors(apiErrors(err, "Failed to save salary config."));
    } finally {
      setSaving(false);
    }
  }

  const totalWithCTC = summary.configured;
  const totalEmployees = summary.total;

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      {/* Summary row */}
      <div className="stats-grid" style={{ marginBottom: 0 }}>
        <div className="stat-card">
          <div className="stat-label">Total Employees</div>
          <div className="stat-value">{totalEmployees}</div>
          <div className="stat-sub">Active in system</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">CTC Configured</div>
          <div className="stat-value" style={{ color: "var(--success)" }}>{totalWithCTC}</div>
          <div className="stat-sub">Ready for payroll</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">CTC Missing</div>
          <div className="stat-value" style={{ color: summary.missing > 0 ? "var(--warn)" : "var(--success)" }}>
            {summary.missing}
          </div>
          <div className="stat-sub">Employees need setup</div>
        </div>
      </div>

      {msg && (
        <div className={`alert ${msg.startsWith("Failed") ? "alert-error" : "alert-success"}`}>
          <i className={`ti ${msg.startsWith("Failed") ? "ti-alert-circle" : "ti-circle-check"}`} />
          {msg}
        </div>
      )}

      {/* Search */}
      <div className="card">
        <div className="card-header">
          <div className="card-title"><i className="ti ti-currency-rupee" /> Employee Salary Configuration</div>
          <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
            {branchOptions.length > 0 && (
              <select className="field-input" style={{ width: 180 }} value={branch} aria-label="Branch"
                onChange={e => { setBranch(e.target.value); setPage(1); }}>
                <option value="">{branchOptions.length > 1 ? "All Branches" : "All (my branch)"}</option>
                {branchOptions.map(b => <option key={b} value={b}>{b}</option>)}
              </select>
            )}
            <div style={{ position: "relative" }}>
              <i className="ti ti-search" style={{ position: "absolute", left: 10, top: "50%", transform: "translateY(-50%)", color: "var(--on-variant)", fontSize: 14 }} />
              <input
                type="text"
                placeholder="Search employees…"
                value={search}
                onChange={e => setSearch(e.target.value)}
                className="field-input"
                style={{ paddingLeft: 32, width: 220 }}
              />
            </div>
            {canEdit && (
              <button className="btn btn-ghost btn-sm" onClick={() => setShowImport(true)}>
                <i className="ti ti-file-import" /> Import Salaries
              </button>
            )}
          </div>
        </div>

        {/* Employees missing CTC — shown at top with warning */}
        {withoutCTC.length > 0 && (
          <>
            <div style={{ padding: "10px 20px 6px", borderTop: "1px solid var(--outline-v)", display: "flex", alignItems: "center", gap: 8 }}>
              <i className="ti ti-alert-circle" style={{ color: "var(--warn)", fontSize: 15 }} />
              <span style={{ fontSize: 12, fontWeight: 600, color: "var(--warn)" }}>
                {summary.missing} employee{summary.missing !== 1 ? "s" : ""} without CTC — assign before running payroll
              </span>
            </div>
            <EmployeeTable
              employees={withoutCTC}
              configById={configById}
              onEdit={openModal}
              highlight="warn"
            />
          </>
        )}

        {/* Employees with CTC */}
        {withCTC.length > 0 && (
          <>
            {withoutCTC.length > 0 && (
              <div style={{ padding: "10px 20px 6px", borderTop: "1px solid var(--outline-v)", display: "flex", alignItems: "center", gap: 8 }}>
                <i className="ti ti-circle-check" style={{ color: "var(--success)", fontSize: 15 }} />
                <span style={{ fontSize: 12, fontWeight: 600, color: "var(--success)" }}>
                  {summary.configured} employee{summary.configured !== 1 ? "s" : ""} configured
                </span>
              </div>
            )}
            <EmployeeTable
              employees={withCTC}
              configById={configById}
              onEdit={openModal}
              onCorrectDate={canEdit ? (emp, config) => {
                setFixDate({ employee: emp, config });
              } : undefined}
              highlight="none"
            />
          </>
        )}

        {salaryLoading && (
          <div style={{ padding: "24px", textAlign: "center", color: "var(--on-variant)" }}>
            <i className="ti ti-loader-2" style={{ fontSize: 20, display: "block", marginBottom: 8 }} />
            Loading…
          </div>
        )}

        {setupError && (
          <div className="alert alert-error" style={{ margin: 16 }}><i className="ti ti-alert-circle" /> {setupError}</div>
        )}

        {!salaryLoading && !setupError && rows.length === 0 && (
          <div style={{ padding: "24px", textAlign: "center", color: "var(--on-variant)", fontSize: 13 }}>
            No employees found
          </div>
        )}

        {setup && setup.total_pages > 1 && (
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", padding: "10px 16px", borderTop: "1px solid var(--outline-v)" }}>
            <span style={{ fontSize: 12, color: "var(--on-variant)" }}>
              Page {setup.page} of {setup.total_pages} · {setup.count} employees
            </span>
            <div style={{ display: "flex", gap: 8 }}>
              <button className="btn btn-ghost btn-sm" disabled={page <= 1} onClick={() => setPage(p => Math.max(1, p - 1))}>
                <i className="ti ti-chevron-left" /> Prev
              </button>
              <button className="btn btn-ghost btn-sm" disabled={page >= setup.total_pages}
                onClick={() => setPage(p => Math.min(setup.total_pages, p + 1))}>
                Next <i className="ti ti-chevron-right" />
              </button>
            </div>
          </div>
        )}
      </div>

      {fixDate && (
        <CorrectEffectiveDateModal
          employeeName={fixDate.employee.full_name}
          config={fixDate.config}
          onClose={() => setFixDate(null)}
          onCorrected={() => {
            setFixDate(null);
            refetchSalaries();
            flash("Effective date corrected. Recompute any open payroll run to apply it.");
          }}
        />
      )}

      {showImport && (
        <SalaryStructureImportModal
          mode="salaries"
          onClose={() => setShowImport(false)}
          onImported={() => refetchSalaries()}
        />
      )}

      {/* Assign / Edit CTC modal */}
      {modal && (() => {
        // Each message is shown next to the section it is about (text unchanged).
        const errors = [...new Set([...formErrors, ...(modal.components ? quickCheck(modal.components) : [])])];
        const warnings = preview?.warnings ?? [];
        const notes = (area: MessageArea) => (
          <Messages errors={errors.filter(e => messageArea(e) === area)} warnings={warnings.filter(w => messageArea(w) === area)} />
        );
        const hasCtc = !!modal.annual_ctc && Number(modal.annual_ctc) > 0;
        return (
          <Modal
            title={
              <>
                <i className="ti ti-currency-rupee" style={{ marginRight: 8 }} />
                {modal.current ? "Update CTC" : "Assign CTC"} — {modal.employee.full_name}
              </>
            }
            onClose={() => setModal(null)}
            size="xl"
            scrollBody
            footer={
              <>
                <span style={{ marginRight: "auto", fontSize: 12, color: "var(--on-variant)", display: "flex", alignItems: "center", gap: 6 }}>
                  {previewing
                    ? <><i className="ti ti-loader-2 animate-spin" /> Calculating…</>
                    : modal.effective_from ? <>Saves a new revision effective {modal.effective_from}</> : null}
                </span>
                <button className="btn btn-ghost" onClick={() => setModal(null)}>Cancel</button>
                <button
                  className="btn btn-filled"
                  onClick={save}
                  disabled={saving || previewing || !modal.annual_ctc || !modal.effective_from || !modal.components}
                >
                  {saving ? <><i className="ti ti-loader-2 animate-spin" /> Saving…</> : <><i className="ti ti-check" /> Save CTC</>}
                </button>
              </>
            }
          >
            <div style={{ display: "flex", flexDirection: "column", gap: 22 }}>
              {/* Employee strip */}
              <div style={{
                display: "flex", flexWrap: "wrap", gap: "6px 16px", justifyContent: "space-between", alignItems: "center",
                padding: "10px 14px", background: "var(--bg-low)", borderRadius: "var(--radius)", fontSize: 12.5, color: "var(--on-variant)",
              }}>
                <span><strong style={{ color: "var(--on-bg)" }}>{modal.employee.employee_id}</strong> · {modal.employee.department || "—"} · {modal.employee.branch || "—"}</span>
                {modal.current && (
                  <span>Current CTC <strong style={{ color: "var(--on-bg)" }}>{fmt(modal.current.annual_ctc)}/year</strong> from {modal.current.effective_from}</span>
                )}
              </div>

              <Section icon="ti-file-description" title="Salary details"
                hint={modal.current
                  ? "Saving creates a new revision. The current one stays in history and in force until the new effective date."
                  : undefined}>
                <div className="form-row cols-3" style={{ marginBottom: 0 }}>
                  <div className="field-group">
                    <label className="field-label" htmlFor="ctc-annual">Annual CTC (₹) *</label>
                    <input
                      id="ctc-annual"
                      type="number"
                      className="field-input"
                      min={0}
                      step={1000}
                      placeholder="e.g. 600000"
                      value={modal.annual_ctc}
                      onChange={e => setModal(m => m ? { ...m, annual_ctc: e.target.value } : m)}
                    />
                    <span style={HELP}>{hasCtc ? `Monthly: ${fmt(Number(modal.annual_ctc) / 12)}` : "\u00a0"}</span>
                  </div>
                  <div className="field-group">
                    <label className="field-label" htmlFor="ctc-effective">Effective From *</label>
                    <input
                      id="ctc-effective"
                      type="date"
                      className="field-input"
                      value={modal.effective_from}
                      onChange={e => setModal(m => m ? { ...m, effective_from: e.target.value } : m)}
                    />
                    <span style={HELP}>Not before the current revision or a paid month.</span>
                  </div>
                  <div className="field-group">
                    <label className="field-label" htmlFor="ctc-structure">Salary Structure</label>
                    <select
                      id="ctc-structure"
                      className="field-input"
                      value={modal.salary_structure}
                      onChange={e => changeStructure(e.target.value)}
                    >
                      <option value="">— Use branch / company default —</option>
                      {(structures ?? []).filter(s => s.is_active).map(s => (
                        <option key={s.id} value={s.id}>{s.name}{s.is_default ? " (Default)" : ""}</option>
                      ))}
                    </select>
                    <span style={HELP}>Starting template; changing it reloads the components.</span>
                  </div>
                </div>
                {notes("details")}
              </Section>

              <Section icon="ti-list-details" title="Salary components"
                hint={<>
                  {preview?.template_structure ? <>From <strong>{preview.template_structure.name}</strong>. </> : null}
                  Changes apply only to this employee&apos;s new revision — not to the shared structure or other employees.
                </>}>
                {!hasCtc ? (
                  <p style={{ ...HELP, margin: 0 }}>Enter the annual CTC to load the components.</p>
                ) : modal.components ? (
                  <SalaryComponentsEditor
                    rows={modal.components}
                    preview={preview}
                    disabled={saving}
                    onChange={rows => setModal(m => (m ? { ...m, components: rows } : m))}
                  />
                ) : (
                  <p style={{ ...HELP, margin: 0 }}><i className="ti ti-loader-2 animate-spin" /> Loading components…</p>
                )}
                {notes("components")}
              </Section>

              {hasCtc && modal.components && (
                <Section icon="ti-calculator" title="Salary summary" hint="Employer PF/ESI are not part of these totals.">
                  <SalarySummary preview={preview} />
                  {notes("summary")}
                </Section>
              )}

              <Section icon="ti-shield-check" title="Statutory eligibility"
                hint="Whether PF, ESI and PT apply to this employee. Follow policy = exactly as the branch / state settings decide.">
                <div className="form-row cols-3" style={{ marginBottom: 0 }}>
                  {([["pf_eligible", "PF"], ["esi_eligible", "ESI"], ["pt_applicable", "Professional Tax"]] as const).map(([key, label]) => (
                    <div className="field-group" key={key}>
                      <label className="field-label" htmlFor={`elig-${key}`}>{label}</label>
                      <select
                        id={`elig-${key}`}
                        className="field-input"
                        value={modal[key] === false ? "no" : "policy"}
                        onChange={e => setModal(m => m ? { ...m, [key]: e.target.value === "no" ? false : null } : m)}
                      >
                        <option value="policy">Follow policy</option>
                        <option value="no">Not deducted for this employee</option>
                      </select>
                    </div>
                  ))}
                </div>
              </Section>

              {preview?.previous && <RevisionComparison preview={preview} />}
            </div>
          </Modal>
        );
      })()}
    </div>
  );
}

// ── Modal layout helpers ───────────────────────────────────────────────────────

function Section({ icon, title, hint, children }: {
  icon: string; title: string; hint?: ReactNode; children: ReactNode;
}) {
  return (
    <section style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      <div>
        <h3 style={{ margin: 0, fontSize: 14, fontWeight: 600, display: "flex", alignItems: "center", gap: 8, color: "var(--on-bg)" }}>
          <i className={`ti ${icon}`} style={{ color: "var(--primary)" }} /> {title}
        </h3>
        {hint && <p style={{ margin: "4px 0 0", fontSize: 12, color: "var(--on-variant)" }}>{hint}</p>}
      </div>
      {children}
    </section>
  );
}

function Messages({ errors, warnings }: { errors: string[]; warnings: string[] }) {
  if (!errors.length && !warnings.length) return null;
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
      {errors.map(e => (
        <div key={e} className="alert alert-error" style={{ marginBottom: 0, padding: "8px 12px" }}>
          <i className="ti ti-alert-circle" /><span>{e}</span>
        </div>
      ))}
      {warnings.map(w => (
        <div key={w} className="alert alert-warn" style={{ marginBottom: 0, padding: "8px 12px" }}>
          <i className="ti ti-alert-triangle" /><span>{w}</span>
        </div>
      ))}
    </div>
  );
}

// ── Sub-component ──────────────────────────────────────────────────────────────

function EmployeeTable({
  employees,
  configById,
  onEdit,
  onCorrectDate,
  highlight,
}: {
  employees: Employee[];
  configById: Map<string, EmployeeSalaryConfig>;
  onEdit: (e: Employee) => void;
  onCorrectDate?: (e: Employee, config: EmployeeSalaryConfig) => void;
  highlight: "warn" | "none";
}) {
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Employee</th>
            <th>Department</th>
            <th>Branch</th>
            <th style={{ textAlign: "right" }}>Annual CTC</th>
            <th style={{ textAlign: "right" }}>Monthly CTC</th>
            <th>Effective From</th>
            <th>Structure</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          {employees.map(emp => {
            const config = configById.get(emp.uuid);
            return (
              <tr key={emp.id} style={highlight === "warn" ? { background: "var(--warn-c)" } : {}}>
                <td>
                  <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                    <div style={{ width: 30, height: 30, borderRadius: "50%", background: "var(--primary)", color: "#fff", display: "flex", alignItems: "center", justifyContent: "center", fontSize: 11, fontWeight: 700, flexShrink: 0 }}>
                      {emp.full_name.charAt(0)}
                    </div>
                    <div>
                      <div style={{ fontWeight: 600, fontSize: 13 }}>{emp.full_name}</div>
                      <div style={{ fontSize: 11, color: "var(--on-variant)" }}>{emp.employee_id}</div>
                    </div>
                  </div>
                </td>
                <td style={{ fontSize: 13 }}>{emp.department || "—"}</td>
                <td style={{ fontSize: 13 }}>{emp.branch || "—"}</td>
                <td style={{ textAlign: "right", fontWeight: 600 }}>
                  {config ? fmt(config.annual_ctc) : <span style={{ color: "var(--warn)", fontSize: 12 }}>Not set</span>}
                </td>
                <td style={{ textAlign: "right", fontSize: 13, color: "var(--on-variant)" }}>
                  {config ? fmt(config.monthly_ctc) : "—"}
                </td>
                <td style={{ fontSize: 12, color: "var(--on-variant)" }}>
                  {config?.effective_from ?? "—"}
                </td>
                <td style={{ fontSize: 12, color: "var(--on-variant)" }}>
                  {config?.structure_name ?? "Default"}
                </td>
                <td>
                  <button className="btn btn-ghost btn-sm" onClick={() => onEdit(emp)}>
                    <i className={`ti ${config ? "ti-edit" : "ti-plus"}`} />
                    {config ? " Edit" : " Assign"}
                  </button>
                  {config && onCorrectDate && (
                    <button className="btn btn-ghost btn-sm" title="Correct a wrongly chosen effective date"
                      onClick={() => onCorrectDate(emp, config)}>
                      <i className="ti ti-calendar-cog" /> Correct date
                    </button>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
