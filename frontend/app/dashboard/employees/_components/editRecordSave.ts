// Saves "Edit full record". The separate sections (family, assets, education, pay, skills) have their own addresses on the server and
// are saved first, each only when it was changed; the employee record goes last. A section that was stored counts as loaded from then
// on, so pressing Save again after a refusal never stores anything twice.

import clientApi from "@/lib/clientApi";
import { parseApiError } from "@/lib/apiError";
import { API } from "@/lib/api/endpoints";
import { tr } from "@/lib/i18n/tr";
import { todayIsoDate } from "@/lib/orgMove";
import type { FamilyNominationResult } from "@/hooks/useFamilyNominationSave";
import type { FamilyEntry, NomineeEntry } from "@/app/onboarding/_components/familyNominationTypes";
import type { ContactChanges } from "./editRecordContact";
import { changedEmployeeFields, isSame, type EditRecordForm } from "./editRecordForm";

/** Where each section is in the edit screen's step list. */
export const EDIT_STEP = { personal: 0, employment: 1, pay: 2, statutory: 3, family: 4, education: 5, documents: 6, assets: 7 } as const;

/** A refusal that is not about a field, such as a lost connection: the screen stays on the step it is on. */
export const NO_STEP = -1;

/** What is on record and what the screen shows. A section that was stored updates both. */
export interface EditProgress { before: EditRecordForm; now: EditRecordForm }

export interface SaveRequest extends EditProgress {
  employeeCode: string;
  employeeUuid: string;
  contactChanges: ContactChanges;
  saveFamily: (family: FamilyEntry[], nominees: NomineeEntry[]) => Promise<FamilyNominationResult>;
  /** The reasons given for correcting details that were read from a document, for the fields of this save. */
  reasonsFor?: (fields: string[]) => Record<string, string> | null;
}

export type SaveResult = EditProgress & (
  | { isSaved: true; hasChanges: boolean }
  | { isSaved: false; step: number; message: string; fieldErrors: Record<string, string> }
);

/** Why a save stopped, and on which step the reason can be seen. */
class SaveStopped extends Error {
  constructor(readonly step: number, message: string, readonly fieldErrors: Record<string, string> = {}) { super(message); }
}

async function attempt<T>(step: number, fallback: string, action: () => Promise<T>): Promise<T> {
  try {
    return await action();
  } catch (err: unknown) {
    const { message, fieldErrors } = parseApiError(err, fallback);
    throw new SaveStopped(step, message, fieldErrors);
  }
}

const STEP_OF_FIELD: Record<string, number> = Object.fromEntries([
  ...["employee_type", "branch", "work_location", "dotted_line_manager_id", "work_mode", "probation_period_months", "notice_period_days",
    "attendance_scheme", "weekly_off_policy", "date_of_joining", "position"].map(field => [field, EDIT_STEP.employment]),
  ...["pan_number", "aadhaar_number", "name_as_per_aadhar", "passport_number", "passport_expiry", "passport_issue_date", "passport_place_of_issue",
    "passport_country_of_issue", "uan_number", "esi_number", "pf_covered", "esi_covered", "account_holder_name", "account_type", "account_number",
    "ifsc_code", "bank_name", "bank_branch_name"].map(field => [field, EDIT_STEP.statutory]),
  ...["core_skills", "certifications"].map(field => [field, EDIT_STEP.education]),
]);

/** What can be refused before anything is sent, so a slip on one step does not leave the others half saved. */
function checkBeforeSaving({ now, before }: EditProgress): void {
  if (now.statutory.uan_number && now.statutory.uan_number.length !== 12) throw new SaveStopped(EDIT_STEP.statutory, tr("UAN must be 12 digits"));
  const { passport_issue_date: issued, passport_expiry: expires } = now.statutory;
  if (issued && expires && expires <= issued) throw new SaveStopped(EDIT_STEP.statutory, tr("Passport expiry must be after the issue date."), { passport_expiry: tr("Passport expiry must be after the issue date.") });
  if (!isSame(before.assetEntries, now.assetEntries) && now.assetEntries.some(entry => !entry.asset_type)) {
    throw new SaveStopped(EDIT_STEP.assets, tr("Select an asset type for every entry."));
  }
}

interface Row { id: string }
interface RowAddress { list: string; detail: (id: string) => string }

/** Brings a stored list in line with the shown one: removed rows deleted, new ones added, changed ones updated, the rest left alone. */
async function saveRows<T extends Row>(
  stored: T[], shown: T[], address: RowAddress, payloadOf: (row: T, isNew: boolean) => object, onProgress: (stored: T[], shown: T[]) => void,
): Promise<void> {
  let before = stored;
  let now = shown;
  for (const gone of stored.filter(row => !shown.some(kept => kept.id === row.id))) {
    await clientApi.delete(address.detail(gone.id));
    before = before.filter(row => row.id !== gone.id);
    onProgress(before, now);
  }
  for (const row of shown) {
    const old = stored.find(entry => entry.id === row.id);
    if (old && isSame(old, row)) continue;
    const response = old
      ? await clientApi.patch<{ data?: T }>(address.detail(row.id), payloadOf(row, false))
      : await clientApi.post<{ data?: T }>(address.list, payloadOf(row, true));
    const saved = response.data?.data ?? row;
    before = old ? before.map(entry => (entry.id === row.id ? saved : entry)) : [...before, saved];
    now = now.map(entry => (entry.id === row.id ? saved : entry));
    onProgress(before, now);
  }
}

type RowSection = "assetEntries" | "educationEntries" | "experienceEntries";

/** Remembers a section as stored: from here on it is both what is on record and what is shown. */
function store<K extends keyof EditRecordForm>(progress: EditProgress, section: K, before: EditRecordForm[K], now: EditRecordForm[K] = before): void {
  progress.before = { ...progress.before, [section]: before };
  progress.now = { ...progress.now, [section]: now };
}

const withoutId = ({ id: _id, ...payload }: Row): object => payload;

async function saveRowSections(progress: EditProgress, uuid: string): Promise<void> {
  const { employees } = API.onboarding;
  const save = <K extends RowSection>(section: K, address: RowAddress, payloadOf: (row: EditRecordForm[K][number], isNew: boolean) => object) =>
    saveRows<EditRecordForm[K][number]>(progress.before[section], progress.now[section], address, payloadOf,
      // Both lists are lists of this section's own rows: they come from it.
      (before, now) => store(progress, section, before as EditRecordForm[K], now as EditRecordForm[K]));
  await attempt(EDIT_STEP.assets, tr("Failed to save assets."), () => save("assetEntries",
    { list: employees.assets(uuid), detail: id => employees.assetDetail(uuid, id) },
    // There is no "issue later" here: adding an asset means it is handed over today.
    (row, isNew) => ({ asset_type: row.asset_type, tag_number: row.tag_number, condition: row.condition, ...(isNew ? { issued_at: todayIsoDate() } : {}) })));
  await attempt(EDIT_STEP.education, tr("Failed to save education & experience details."), async () => {
    await save("educationEntries", { list: employees.education(uuid), detail: id => employees.educationDetail(uuid, id) }, withoutId);
    await save("experienceEntries", { list: employees.experience(uuid), detail: id => employees.experienceDetail(uuid, id) }, withoutId);
  });
}

async function saveFamilySection(progress: EditProgress, saveFamily: SaveRequest["saveFamily"]): Promise<void> {
  const { before, now } = progress;
  if (isSame([before.familyEntries, before.nomineeEntries], [now.familyEntries, now.nomineeEntries])) return;
  const { saved, problem } = await saveFamily(now.familyEntries, now.nomineeEntries);
  if (!saved) throw new SaveStopped(EDIT_STEP.family, problem);
  store(progress, "familyEntries", saved.family);
  store(progress, "nomineeEntries", saved.nominees);
}

/** A changed CTC or salary structure is a new pay revision from today; an unchanged one never creates a revision. */
async function savePay(progress: EditProgress, uuid: string): Promise<void> {
  const { annual_ctc, salary_structure } = progress.now.employment;
  const held = progress.before.employment;
  if (!annual_ctc || (annual_ctc === held.annual_ctc && salary_structure === held.salary_structure)) return;
  await attempt(EDIT_STEP.pay, tr("Failed to save the CTC change."), () => clientApi.post(API.payroll.employeeSalary, {
    employee: uuid, annual_ctc, effective_from: todayIsoDate(), salary_structure: salary_structure || null,
    reason: "other", reason_note: "Updated via Edit record",
  }));
  store(progress, "employment", { ...held, annual_ctc, salary_structure }, progress.now.employment);
}

async function saveSkills(progress: EditProgress, uuid: string): Promise<void> {
  const held = progress.before.employment;
  const { primary_skills = [], secondary_skills = [] } = progress.now.employment;
  if (isSame([held.primary_skills ?? [], held.secondary_skills ?? []], [primary_skills, secondary_skills])) return;
  await attempt(EDIT_STEP.employment, tr("Failed to save the skills."), () => clientApi.put(API.employees.skills(uuid), { primary_skills, secondary_skills }));
  store(progress, "employment", { ...held, primary_skills, secondary_skills }, progress.now.employment);
}

async function saveEmployee(progress: EditProgress, request: SaveRequest): Promise<void> {
  const changes = { ...changedEmployeeFields(progress.before, progress.now), ...request.contactChanges };
  if (Object.keys(changes).length === 0) return;
  const reasons = request.reasonsFor?.(Object.keys(changes)) ?? null;
  try {
    await clientApi.put(API.employees.detail(request.employeeCode), reasons ? { ...changes, correction_reasons: reasons } : changes);
  } catch (err: unknown) {
    const { message, fieldErrors } = parseApiError(err, tr("Failed to save changes. Please try again."));
    const field = Object.keys(fieldErrors)[0];
    throw new SaveStopped(field === undefined ? NO_STEP : STEP_OF_FIELD[field] ?? EDIT_STEP.personal, message, fieldErrors);
  }
}

/** Saves everything that differs from the loaded record. On a refusal the result says why, on which step (NO_STEP: not about one step),
 * and what has been stored up to there; nothing typed is lost. */
export async function saveEditedRecord(request: SaveRequest): Promise<SaveResult> {
  const progress: EditProgress = { before: request.before, now: request.now };
  const hasChanges = !isSame(request.before, request.now);
  try {
    checkBeforeSaving(progress);
    await saveFamilySection(progress, request.saveFamily);
    await saveRowSections(progress, request.employeeUuid);
    await savePay(progress, request.employeeUuid);
    await saveSkills(progress, request.employeeUuid);
    await saveEmployee(progress, request);
    return { before: progress.now, now: progress.now, isSaved: true, hasChanges };
  } catch (err: unknown) {
    const stopped = err instanceof SaveStopped ? err : new SaveStopped(NO_STEP, tr("Failed to save changes. Please try again."));
    return { ...progress, isSaved: false, step: stopped.step, message: stopped.message, fieldErrors: stopped.fieldErrors };
  }
}
