"use client";

import { useState, useEffect, useCallback, useRef } from "react";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { usePermission } from "@/hooks/usePermission";
import { useCurrentUser } from "@/hooks/useCurrentUser";
import { useMasterDataRefresh } from "@/hooks/useMasterDataRefresh";
import { isUnrestrictedUser } from "@/lib/auth";
import Modal from "@/components/Modal";
import { useT } from "@/hooks/useI18n";
import { tr } from "@/lib/i18n/tr";
import type { GSTRegistration } from "@/types/company";
import {
  type StateObj, type CityObj, type Branch, type BranchStats, type BranchDistribution,
  type Envelope, type Paginated, type BranchAdminSeat, type ApiEmployeeOption, type LeaderForm, type BranchForm, type CurrentBranchAdmin,
  EMPTY_LEADER, EMPTY_BRANCH_FORM, branchToForm, isLeaderActive, EMAIL_RE, OTHER_CITY, BRANCH_NAME_RE, CITY_NAME_RE,
} from "./_data";
import BranchFormBody from "./BranchFormBody";
import { loadBranchAdminOptions } from "./branchAdminOptions";
import BranchCard from "./BranchCard";
import EmployeeDistributionChart from "./EmployeeDistributionChart";
import { TransferConfirmModal, HqConfirmModal, DeleteConfirmModal, type TransferConfirmState } from "./BranchConfirmModals";

export default function BranchManagement() {
  const t = useT();
  const user      = useCurrentUser();
  const canEdit   = usePermission("settings.edit");
  const isHrAdmin = !isUnrestrictedUser(user) && !!user?.branch;

  const [branches, setBranches] = useState<Branch[]>([]);
  const [stats, setStats] = useState<BranchStats>({ total_branches: 0, total_employees: 0, total_active_branches: 0, total_inactive_branches: 0, total_cities: 0 });
  const [distribution, setDistribution] = useState<BranchDistribution[]>([]);
  
  const [states, setStates] = useState<StateObj[]>([]);
  const [cities, setCities] = useState<CityObj[]>([]);
  // Full GST Registrations list (Company Profile) — used both to warn "no
  // GSTIN for this state yet" and, when a state has more than one, to let
  // the admin pick exactly which one this branch should use.
  const [gstRegistrations, setGstRegistrations] = useState<GSTRegistration[]>([]);
  const [newCityName, setNewCityName] = useState("");
  const newCityRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const [isLoading,     setIsLoading]     = useState(true);
  const [error,         setError]         = useState<string | null>(null);
  const [saveError,     setSaveError]     = useState<string | null>(null);
  const [fieldErrors,   setFieldErrors]   = useState<Record<string, string>>({});
  // Clears the messages for just these fields (the form sections call this as the person edits them).
  const clearFieldErrors = useCallback((...keys: string[]) => {
    setFieldErrors(previous => { const next = { ...previous }; keys.forEach(key => { delete next[key]; }); return next; });
  }, []);
  const [codeLoading,   setCodeLoading]   = useState(false);
  const [citiesLoading, setCitiesLoading] = useState(false);
  const [saving,        setSaving]        = useState(false);
  const [hqConfirm,     setHqConfirm]     = useState(false);
  const [deleteConfirm, setDeleteConfirm] = useState<Branch | null>(null);
  const [deleteError,   setDeleteError]   = useState<string | null>(null);
  const [deleting,      setDeleting]      = useState(false);

  const [modalMode, setModalMode] = useState<"add" | "edit" | null>(null);

  // Optional "assign leadership" field on the Add Branch form — a fresh
  // branch has no one in it, so this lets the admin assign its first Branch
  // Admin in the same step instead of having to find the new branch again
  // afterward on the Employees page. Optional — leaving it blank is fine.
  const [branchAdminForm, setBranchAdminForm] = useState<LeaderForm>(EMPTY_LEADER);
  // What the admin section was filled with when the form opened (Edit: the current admin). Saving
  // only assigns an admin when this changed, so an untouched Edit never re-runs the assignment.
  const initialLeaderRef = useRef<LeaderForm>(EMPTY_LEADER);
  const [currentAdmin, setCurrentAdmin] = useState<CurrentBranchAdmin | null>(null);
  const [leaderErrors,    setLeaderErrors]    = useState<Record<string, string>>({});
  const [branchAdminSeats, setBranchAdminSeats] = useState<BranchAdminSeat[]>([]);
  const [leaderEmployees, setLeaderEmployees] = useState<ApiEmployeeOption[]>([]);
  const [inviteAlert, setInviteAlert] = useState<{ type: "warn" | "success"; text: string } | null>(null);
  const [transferConfirm, setTransferConfirm] = useState<TransferConfirmState | null>(null);
  const [transferChecking, setTransferChecking] = useState(false);

  const [editForm, setEditForm] = useState<BranchForm>(EMPTY_BRANCH_FORM);
  // Edit loads the record fresh from GET /branch/branches/<id>/. The request id drops a late
  // response from a Company Code clicked earlier, so it can never overwrite the one now open.
  const [editLoading, setEditLoading] = useState(false);
  const editRequestRef = useRef(0);

  // Best-effort only: a problem with the GST registrations must never block the Company Codes page itself.
  const loadGstRegistrations = useCallback(() => {
    clientApi
      .get<Envelope<Paginated<GSTRegistration>>>(API.settings.gstRegistrations.list, { params: { page_size: 100 } })
      .then(response => setGstRegistrations(response.data.data?.results ?? []))
      .catch(() => {});
  }, []);
  useMasterDataRefresh("gstRegistration", loadGstRegistrations);

  // A position or employee added in another tab appears in the admin section; everything already filled in stays as it is.
  const reloadAdminOptions = () => {
    if (!modalMode) return;
    const requestId = editRequestRef.current;
    loadBranchAdminOptions().then(({ seats, employees }) => {
      if (requestId !== editRequestRef.current) return;  // another form was opened meanwhile
      const admin = currentAdmin?.employee;
      setBranchAdminSeats(modalMode === "add" ? seats.filter(seat => !seat.holder_name) : seats);
      setLeaderEmployees(admin && !employees.some(employee => employee.id === admin.id) ? [admin, ...employees] : employees);
    });
  };
  useMasterDataRefresh("branchAdminPosition", reloadAdminOptions);
  useMasterDataRefresh("employee", reloadAdminOptions);

  const fetchData = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      const [branchesRes, statsRes, distRes, statesRes] = await Promise.all([
        clientApi.get<Envelope<Paginated<Branch>>>(API.branches.list),
        clientApi.get<Envelope<BranchStats>>(API.branches.stats),
        clientApi.get<Envelope<BranchDistribution[]>>(API.branches.distribution),
        clientApi.get<Envelope<StateObj[]>>(API.branches.states),
      ]);
      setBranches(branchesRes.data.data?.results ?? []);
      setStats(statsRes.data.data ?? { total_branches: 0, total_employees: 0, total_active_branches: 0, total_inactive_branches: 0, total_cities: 0 });
      setDistribution(distRes.data.data ?? []);
      setStates(statesRes.data.data ?? []);
      loadGstRegistrations();
    } catch (err: unknown) {
      const e = err as { message?: string };
      setError(e.message ?? tr("Failed to load branch data."));
    } finally {
      setIsLoading(false);
    }
  }, [loadGstRegistrations]);

  useEffect(() => {
    fetchData();
  }, [fetchData]);

  useEffect(() => {
    if (editForm.state) {
      setCitiesLoading(true);
      setCities([]);
      clientApi.get(API.branches.cities(editForm.state))
        .then(res => setCities(res.data?.data ?? []))
        .catch(() => setCities([]))
        .finally(() => setCitiesLoading(false));
    } else {
      setCities([]);
    }
  }, [editForm.state]);

  // Auto-fill the GST Registration when the selected state has exactly one
  // match — no ambiguity, so no need to make the admin pick it explicitly.
  // Never overrides an existing explicit selection (checked inside the
  // updater, not the effect body, so it stays out of the dependency array).
  useEffect(() => {
    const stateName = states.find(s => String(s.id) === editForm.state)?.name;
    if (!stateName) return;
    const matches = gstRegistrations.filter(r => r.state === stateName);
    if (matches.length !== 1) return;
    setEditForm(prev => (prev.gst_registration ? prev : { ...prev, gst_registration: matches[0].id }));
  }, [editForm.state, gstRegistrations, states]);

  useEffect(() => {
    if (modalMode === "add" && editForm.city && editForm.city !== OTHER_CITY) {
      setCodeLoading(true);
      setEditForm(prev => ({ ...prev, branch_code: "" }));
      clientApi.get(API.branches.previewCode, { params: { city_id: editForm.city } })
        .then(res => {
          const d = res.data?.data ?? res.data;
          setEditForm(prev => ({ ...prev, branch_code: d?.branch_code ?? "" }));
        })
        .catch(() => {})
        .finally(() => setCodeLoading(false));
    }
  }, [editForm.city, modalMode]);

  // Preview the branch code for a not-yet-created city (debounced on the typed name).
  useEffect(() => {
    if (modalMode !== "add" || editForm.city !== OTHER_CITY) return;
    if (newCityRef.current) clearTimeout(newCityRef.current);
    const name = newCityName.trim();
    if (!CITY_NAME_RE.test(name)) {
      setCodeLoading(false);
      setEditForm(prev => ({ ...prev, branch_code: "" }));
      return;
    }
    setCodeLoading(true);
    newCityRef.current = setTimeout(() => {
      clientApi.get(API.branches.previewCode, { params: { city_name: name } })
        .then(res => {
          const d = res.data?.data ?? res.data;
          setEditForm(prev => ({ ...prev, branch_code: d?.branch_code ?? "" }));
        })
        .catch(() => {})
        .finally(() => setCodeLoading(false));
    }, 400);
  }, [editForm.city, newCityName, modalMode]);

  const validate = () => {
    const errs: Record<string, string> = {};
    const name = editForm.branch_name.trim();
    const addr = editForm.address.trim();

    if (!editForm.state)       errs.state       = t("Please select a state.");
    if (!editForm.city)        errs.city        = t("Please select a city.");
    else if (editForm.city === OTHER_CITY) {
      const cityName = newCityName.trim();
      if (!cityName)                       errs.new_city_name = t("Please enter a city name.");
      else if (!CITY_NAME_RE.test(cityName)) errs.new_city_name = t("City name may only contain letters, spaces, hyphens and apostrophes.");
    }
    if (!name)                 errs.branch_name = t("Branch name is required.");
    else if (name.length > 200) errs.branch_name = t("Branch name must be under 200 characters.");
    else if (!BRANCH_NAME_RE.test(name))
                                errs.branch_name = t("Branch name may only contain letters, numbers, spaces, & - and . characters.");
    if (!addr)                 errs.address     = t("Address is required.");
    if (codeLoading)           errs.branch_code = t("Branch code is still generating, please wait.");

    if (editForm.state && !editForm.gst_registration) {
      const stateName = states.find(s => String(s.id) === editForm.state)?.name;
      const matchCount = stateName ? gstRegistrations.filter(r => r.state === stateName).length : 0;
      if (matchCount > 1) {
        errs.gst_registration = t("{stateName} has {matchCount} GST registrations on file — select which one this branch uses.", { stateName: stateName ?? "", matchCount });
      }
    }
    if (modalMode === "add" && !editForm.branch_code && !codeLoading)
                               errs.branch_code = t("Branch code could not be generated. Try re-selecting the city.");

    if (editForm.geofencing_enabled) {
      const lat = editForm.latitude.trim();
      const lon = editForm.longitude.trim();

      if (!lat && !lon) {
        errs.latitude = t("Latitude and longitude are required to enable geofencing.");
      } else if (!lat || !lon) {
        if (!lat) errs.latitude  = t("Both latitude and longitude must be provided together.");
        if (!lon) errs.longitude = t("Both latitude and longitude must be provided together.");
      } else {
        if (isNaN(Number(lat))) errs.latitude  = t("Latitude must be a valid number.");
        else if (Math.abs(Number(lat)) > 90) errs.latitude = t("Latitude must be between -90 and 90 degrees.");
        if (isNaN(Number(lon))) errs.longitude = t("Longitude must be a valid number.");
        else if (Math.abs(Number(lon)) > 180) errs.longitude = t("Longitude must be between -180 and 180 degrees.");
        if (!errs.latitude && !errs.longitude && Number(lat) === 0 && Number(lon) === 0) {
          errs.latitude = t("0, 0 is not a real office location. Enter the office coordinates.");
        }
      }

      const radius = editForm.allowed_radius_meters.trim();
      if (!radius) errs.allowed_radius_meters = t("Allowed radius is required.");
      else if (isNaN(Number(radius)) || Number(radius) < 10 || Number(radius) > 5000)
                    errs.allowed_radius_meters = t("Allowed radius must be between 10 and 5000 metres.");
    }

    return errs;
  };

  // Only validates a leader row if the admin actually started filling it in —
  // an untouched row is simply skipped, not an error.
  const validateLeaders = () => {
    const errs: Record<string, string> = {};
    const f = branchAdminForm;
    if (isLeaderActive(f)) {
      if (f.mode === "existing") {
        if (!f.employeeId) errs.branchAdminEmployee = t("Select an employee.");
        // Admin access comes from the seat; moving someone in without one never made them admin.
        if (!f.positionId) errs.branchAdminPosition = t("Select the position they will hold.");
      } else {
        if (!f.name.trim())        errs.branchAdminName        = t("Name is required.");
        if (!f.email.trim())       errs.branchAdminEmail       = t("Email is required.");
        else if (!EMAIL_RE.test(f.email.trim())) errs.branchAdminEmail = t("Enter a valid email.");
        if (!f.positionId)         errs.branchAdminPosition    = t("Select the position they will hold.");
      }
    }
    return errs;
  };

  const shouldApplyLeader = () => {
    const current = branchAdminForm;
    if (!isLeaderActive(current)) return false;
    const initial = initialLeaderRef.current;
    const isUnchangedAdmin = current.mode === "existing" && initial.mode === "existing"
      && current.employeeId === initial.employeeId && current.positionId === initial.positionId;
    return !isUnchangedAdmin;
  };

  // Two ways to fill the leadership slot:
  //  - "existing": re-roles/re-branches an employee who already works here —
  //    a transfer, not a new hire, so it only ever touches role + branch.
  //  - "new": reuses the same employee-creation endpoint/invite mechanism as
  //    the Employees page — same generated temp password, same
  //    must-change-password welcome email — pre-scoped to the branch that
  //    was just created. Designation is pre-filled with a sensible default
  //    but shown and editable, not decided silently. No department — a
  //    Branch Admin oversees every department in the branch, not one, so
  //    the backend doesn't require it for this role (see
  //    EmployeeListCreateView.post's department_required check).
  const applyLeaderRole = async (f: LeaderForm, branchName: string) => {
    if (f.mode === "existing") {
      // Admin access = holding a branch-wide seat while working in this Company Code, so both are
      // set: the branch move (as before) and the seat, via the Org Chart's own "assign holder" call.
      const employee = leaderEmployees.find(e => e.id === f.employeeId);
      if (!employee) throw new Error(t("The selected employee could not be found. Reopen the form and try again."));
      await clientApi.put(API.employees.detail(f.employeeId), { branch: branchName });
      const seat = branchAdminSeats.find(s => s.id === f.positionId);
      if (seat?.holder !== employee.uuid) {
        await clientApi.post(API.orgStructure.positions.placements(f.positionId), {
          employee: employee.uuid,
          effective_from: new Date().toISOString().slice(0, 10),
        });
      }
      return;
    }

    const name = f.name.trim();
    const splitAt = name.indexOf(" ");
    const first_name = splitAt === -1 ? name : name.slice(0, splitAt);
    const last_name  = splitAt === -1 ? name : name.slice(splitAt + 1).trim() || name;
    await clientApi.post(API.employees.list, {
      first_name, last_name,
      email: f.email.trim(),
      position: f.positionId,
      branch: branchName,
      date_of_joining: new Date().toISOString().slice(0, 10),
    });
  };

  const doSave = async () => {
    setSaveError(null);
    setHqConfirm(false);
    const payload: Record<string, unknown> = {
      branch_name:    editForm.branch_name.trim(),
      address:        editForm.address.trim(),
      state:          editForm.state,
      gst_registration: editForm.gst_registration || null,
      status:         editForm.status,
      is_headquarter: editForm.is_headquarter,
      is_metro:       editForm.is_metro,
      geofencing_enabled:    editForm.geofencing_enabled,
      latitude:              editForm.geofencing_enabled ? Number(editForm.latitude)  : null,
      longitude:             editForm.geofencing_enabled ? Number(editForm.longitude) : null,
      // allowed_radius_meters is a non-nullable field on the backend (default 150) —
      // unlike latitude/longitude, it can't be sent as null when geofencing is off.
      allowed_radius_meters: editForm.geofencing_enabled ? Number(editForm.allowed_radius_meters) : 150,
    };
    if (editForm.city === OTHER_CITY) {
      payload.new_city_name = newCityName.trim();
    } else {
      payload.city = editForm.city;
    }
    setSaving(true);
    try {
      if (modalMode === "edit") {
        await clientApi.patch(API.branches.detail(editForm.id), payload);
      } else {
        await clientApi.post(API.branches.list, payload);
      }
      const branchName = editForm.branch_name.trim();
      setModalMode(null);
      fetchData();
      if (modalMode === "edit") setInviteAlert({ type: "success", text: t("{branchName} was updated.", { branchName }) });

      // Leadership assignment runs after the branch is already saved and the
      // modal is closed — the branch itself must never be blocked or rolled
      // back by a problem with this optional, secondary step.
      if (shouldApplyLeader()) {
        const isAdd = modalMode === "add";
        try {
          await applyLeaderRole(branchAdminForm, branchName);
          setInviteAlert({
            type: "success",
            text: branchAdminForm.mode === "new"
              ? (isAdd ? t("{branchName} was created and its Company Code Admin was invited by email.", { branchName }) : t("{branchName} was updated and its Company Code Admin was invited by email.", { branchName }))
              : (isAdd ? t("{branchName} was created and its Company Code Admin was assigned.", { branchName }) : t("{branchName} was updated and its Company Code Admin was assigned.", { branchName })),
          });
        } catch (e) {
          setInviteAlert({
            type: "warn",
            text: isAdd
              ? t("{branchName} was created, but assigning its Company Code Admin failed: {reason} — use the Employees page instead.", { branchName, reason: (e as { message?: string })?.message ?? t("unknown error") })
              : t("{branchName} was updated, but assigning its Company Code Admin failed: {reason} — use the Employees page instead.", { branchName, reason: (e as { message?: string })?.message ?? t("unknown error") }),
          });
        }
        setBranchAdminForm(EMPTY_LEADER);
      }
    } catch (err: unknown) {
      const e = err as { message?: string };
      setSaveError(e.message ?? t("Failed to save branch."));
    } finally {
      setSaving(false);
    }
  };

  const handleSave = async () => {
    setSaveError(null);
    const errs = validate();
    const leaderErrs = shouldApplyLeader() ? validateLeaders() : {};
    if (Object.keys(errs).length > 0 || Object.keys(leaderErrs).length > 0) {
      setFieldErrors(errs);
      setLeaderErrors(leaderErrs);
      // The admin section can be folded away; it opens by itself when it has a problem, and this says why Save did nothing.
      if (Object.keys(leaderErrs).length > 0) {
        setSaveError(t("Complete the Company Code Admin details, or clear them to save without an admin."));
      }
      return;
    }
    setFieldErrors({});
    setLeaderErrors({});
    const existingHq = branches.find(
      b => b.is_headquarter && b.id !== editForm.id
    );
    if (editForm.is_headquarter && existingHq) {
      setHqConfirm(true);
      return;
    }

    // Transferring a real, already-employed person is a bigger deal than
    // inviting someone new — confirm it explicitly, and warn if they
    // currently manage people or are someone's HR (those relationships
    // don't get reassigned automatically by this transfer).
    if (shouldApplyLeader() && branchAdminForm.mode === "existing" && branchAdminForm.employeeId) {
      const employee = leaderEmployees.find(e => e.id === branchAdminForm.employeeId);
      if (employee) {
        setTransferChecking(true);
        try {
          // reporting_manager_id / hr_id filter on the FK's real primary key
          // (a UUID), not the human-readable employee_id code used elsewhere.
          const [reportsRes, hrRes] = await Promise.all([
            clientApi.get<{ data: { count: number } }>(API.employees.list, {
              params: { reporting_manager_id: employee.uuid, page_size: 1 },
            }),
            clientApi.get<{ data: { count: number } }>(API.employees.list, {
              params: { hr_id: employee.uuid, page_size: 1 },
            }),
          ]);
          setTransferConfirm({
            employee,
            reportsCount: reportsRes.data.data?.count ?? 0,
            hrForCount: hrRes.data.data?.count ?? 0,
          });
        } catch {
          // The check itself failing shouldn't block the transfer — just
          // confirm without the relationship counts.
          setTransferConfirm({ employee, reportsCount: 0, hrForCount: 0 });
        } finally {
          setTransferChecking(false);
        }
        return;
      }
    }

    doSave();
  };

  const handleEditBranch = (branch: Branch) => {
    setSaveError(null);
    setFieldErrors({});
    setLeaderErrors({});
    setBranchAdminForm(EMPTY_LEADER);
    initialLeaderRef.current = EMPTY_LEADER;
    setCurrentAdmin(null);
    setBranchAdminSeats([]);
    setLeaderEmployees([]);
    setTransferConfirm(null);
    setModalMode("edit");
    setNewCityName("");
    // Cleared first so nothing from the previously opened Company Code shows while this one loads.
    setEditForm({ ...EMPTY_BRANCH_FORM, id: branch.id, branch_name: branch.branch_name });
    const requestId = ++editRequestRef.current;
    setEditLoading(true);
    loadEditDetails(branch.id, requestId);
  };

  // GET the Company Code, then the admin section's options and current admin, before showing the form.
  const loadEditDetails = async (branchId: number, requestId: number) => {
    const loadFailed = t("Could not load this Company Code's saved details. Close the form and try again.");
    try {
      const res = await clientApi.get<Envelope<Branch>>(API.branches.detail(branchId));
      const saved = res.data.data;
      if (requestId !== editRequestRef.current) return;
      if (!saved) { setSaveError(loadFailed); return; }
      const options = await loadBranchAdminOptions(saved.branch_name);
      if (requestId !== editRequestRef.current) return;
      const admin = options.currentAdmin;
      const leader: LeaderForm = admin
        ? { ...EMPTY_LEADER, mode: "existing", employeeId: admin.employee.id, positionId: admin.positionId }
        : EMPTY_LEADER;
      initialLeaderRef.current = leader;
      setCurrentAdmin(admin);
      setBranchAdminSeats(options.seats);
      setLeaderEmployees(options.employees);
      setBranchAdminForm(leader);
      setEditForm(branchToForm(saved));
    } catch (err: unknown) {
      if (requestId !== editRequestRef.current) return;
      const e = err as { message?: string };  // clientApi rejects with the server's message
      setSaveError(e.message ?? loadFailed);
    } finally {
      if (requestId === editRequestRef.current) setEditLoading(false);
    }
  };

  const doDelete = async () => {
    if (!deleteConfirm) return;
    setDeleting(true);
    setDeleteError(null);
    try {
      await clientApi.delete(API.branches.detail(deleteConfirm.id));
      setDeleteConfirm(null);
      fetchData();
    } catch (err: unknown) {
      const e = err as { message?: string };
      setDeleteError(e.message ?? t("Failed to delete branch."));
    } finally {
      setDeleting(false);
    }
  };

  // Non-superusers are scoped to their assigned branch; system_admin sees all.
  const visibleBranches = isHrAdmin
    ? branches.filter(b => b.branch_name === user?.branch)
    : branches;

  const selectedStateName = states.find(s => String(s.id) === editForm.state)?.name;
  const gstOptionsForState = selectedStateName
    ? gstRegistrations.filter(r => r.state === selectedStateName)
    : [];
  const missingGstForState = !!selectedStateName && gstOptionsForState.length === 0;
  // Only force a choice when it's genuinely ambiguous — one match can be
  // used without making the admin pick it explicitly.
  const gstChoiceRequired = gstOptionsForState.length > 1;

  if (isLoading && branches.length === 0) {
    return <div className="p-8 text-center text-[var(--on-variant)]">{t("Loading Company Codes...")}</div>;
  }

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">{t("Company Codes")}</h1>
          <p className="page-sub">{isHrAdmin ? t("Your Company Code details") : t("Manage all Company Code locations")}</p>
        </div>
        {canEdit && (
          <div className="page-actions">
            <button className="btn btn-filled" onClick={() => {
              setSaveError(null);
              setModalMode("add");
              setFieldErrors({});
              setLeaderErrors({});
              setBranchAdminForm(EMPTY_LEADER);
              setTransferConfirm(null);
              setNewCityName("");
              editRequestRef.current += 1;  // a still-pending Edit load must not fill the Add form
              setEditLoading(false);
              setEditForm(EMPTY_BRANCH_FORM);
              initialLeaderRef.current = EMPTY_LEADER;
              setCurrentAdmin(null);
              const requestId = editRequestRef.current;
              loadBranchAdminOptions().then(options => {
                if (requestId !== editRequestRef.current) return;  // another form was opened meanwhile
                // A new person needs an empty seat: a filled one already has someone in it.
                setBranchAdminSeats(options.seats.filter(seat => !seat.holder_name));
                setLeaderEmployees(options.employees);
              });
            }}>
              <i className="ti ti-plus" /> {t("Add Company Code")}
            </button>
          </div>
        )}
      </div>

      {error && (
        <div className="alert alert-error mb-24">
          <i className="ti ti-alert-circle" /> {error}
        </div>
      )}

      {inviteAlert && (
        <div className={`alert ${inviteAlert.type === "warn" ? "alert-warn" : "alert-success"} mb-24`}>
          <i className={`ti ${inviteAlert.type === "warn" ? "ti-alert-triangle" : "ti-check"}`} />
          <span style={{ flex: 1 }}>{inviteAlert.text}</span>
          <button
            type="button"
            onClick={() => setInviteAlert(null)}
            style={{ background: "none", border: "none", cursor: "pointer", color: "inherit", padding: 0, marginLeft: 12 }}
            aria-label={t("Dismiss")}
          >
            <i className="ti ti-x" />
          </button>
        </div>
      )}

      <div className="stats-grid">
        <div className="stat-card">
          <div className="stat-icon si-primary"><i className="ti ti-building" /></div>
          <div className="stat-label">{t("Total Company Codes")}</div>
          <div className="stat-value">{stats.total_branches}</div>
        </div>
        <div className="stat-card">
          <div className="stat-icon si-success"><i className="ti ti-users" /></div>
          <div className="stat-label">{t("Total Workforce")}</div>
          <div className="stat-value">{stats.total_employees}</div>
        </div>
        <div className="stat-card">
          <div className="stat-icon si-info"><i className="ti ti-map-pin" /></div>
          <div className="stat-label">{t("Cities Covered")}</div>
          <div className="stat-value">{stats.total_cities}</div>
        </div>
        <div className="stat-card">
          <div className="stat-icon si-warn"><i className="ti ti-building-skyscraper" /></div>
          <div className="stat-label">{t("Active Company Codes")}</div>
          <div className="stat-value">{stats.total_active_branches}</div>
        </div>
      </div>

      {visibleBranches.length > 0 ? (
        <div className="grid-2 mb-24">
          {visibleBranches.map(branch => (
            <BranchCard
              key={branch.id}
              branch={branch}
              canEdit={canEdit}
              onEdit={handleEditBranch}
              onDelete={b => { setDeleteError(null); setDeleteConfirm(b); }}
            />
          ))}
        </div>
      ) : (
        <div className="empty-state mb-24 card">
          <i className="ti ti-building-skyscraper" />
          <h3>{t("No Company Codes Found")}</h3>
          <p>{t("You haven't added any Company Codes yet.")}</p>
        </div>
      )}

      <EmployeeDistributionChart distribution={distribution} />

      {modalMode && (
        <Modal
          title={
            <>
              <i className="ti ti-building-skyscraper" style={{ marginRight: "8px" }} />
              {modalMode === "add" ? t("Add New Company Code") : t("Edit Company Code: {name}", { name: editForm.branch_name })}
            </>
          }
          onClose={() => setModalMode(null)}
          size="lg"
          maxWidth={1000}
          scrollBody
          footer={
            <>
              <button className="btn btn-ghost" onClick={() => setModalMode(null)}>{t("Cancel")}</button>
              <button
                className="btn btn-filled"
                onClick={handleSave}
                disabled={saving || codeLoading || citiesLoading || transferChecking || editLoading || (modalMode === "edit" && !editForm.branch_code)}
              >
                {saving ? (
                  <><i className="ti ti-loader-2" style={{ animation: "spin 1s linear infinite", marginRight: "6px" }} />{modalMode === "add" ? t("Creating…") : t("Saving…")}</>
                ) : transferChecking ? (
                  <><i className="ti ti-loader-2" style={{ animation: "spin 1s linear infinite", marginRight: "6px" }} />{t("Checking…")}</>
                ) : codeLoading || citiesLoading ? (
                  <><i className="ti ti-loader-2" style={{ animation: "spin 1s linear infinite", marginRight: "6px" }} />{t("Please wait…")}</>
                ) : modalMode === "add" ? t("Create Branch") : t("Save Changes")}
              </button>
            </>
          }
        >
              {saveError && (
                <div className="alert alert-error mb-16">
                  <i className="ti ti-alert-circle" /> {saveError}
                </div>
              )}
              {editLoading ? (
                <div className="p-8 text-center text-[var(--on-variant)]">
                  <i className="ti ti-loader-2" style={{ animation: "spin 1s linear infinite", marginRight: "6px" }} />
                  {t("Loading saved details…")}
                </div>
              ) : modalMode === "edit" && !editForm.branch_code ? null : (
              <BranchFormBody
                form={editForm}
                onChange={patch => setEditForm(previous => ({ ...previous, ...patch }))}
                clearErrors={clearFieldErrors}
                errors={fieldErrors}
                states={states}
                cities={cities}
                citiesLoading={citiesLoading}
                codeLoading={codeLoading}
                newCityName={newCityName}
                setNewCityName={setNewCityName}
                gst={{ stateName: selectedStateName, options: gstOptionsForState, missing: missingGstForState, choiceRequired: gstChoiceRequired }}
                admin={{
                  form: branchAdminForm, setForm: setBranchAdminForm, employees: leaderEmployees, seats: branchAdminSeats,
                  errors: leaderErrors, currentAdmin: modalMode === "edit" ? currentAdmin : null,
                }}
              />
              )}
        </Modal>
      )}

      {transferConfirm && (
        <TransferConfirmModal
          state={transferConfirm}
          onClose={() => setTransferConfirm(null)}
          onConfirm={() => { setTransferConfirm(null); doSave(); }}
        />
      )}

      {hqConfirm && (
        <HqConfirmModal onClose={() => setHqConfirm(false)} onConfirm={doSave} />
      )}

      {deleteConfirm && (
        <DeleteConfirmModal
          branchName={deleteConfirm.branch_name}
          deleting={deleting}
          error={deleteError}
          onClose={() => setDeleteConfirm(null)}
          onConfirm={doDelete}
        />
      )}
    </>
  );
}
