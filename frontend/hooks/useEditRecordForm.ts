"use client";

// Loads one employee into the "Edit full record" form: the record itself, its lists and its pay. If the record or a list cannot be
// read, the screen says so instead of showing blanks that a save would store.

import { useCallback, useEffect, useState } from "react";
import clientApi from "@/lib/clientApi";
import { parseApiError } from "@/lib/apiError";
import { API } from "@/lib/api/endpoints";
import { tr } from "@/lib/i18n/tr";
import type { HireDocument } from "@/components/DocUploadButton";
import type { EducationExperienceFieldConfigResponse } from "@/types/onboardingFieldConfig";
import type { EmployeeSalaryConfig } from "@/types/payroll";
import type { ApiEmployee } from "@/app/dashboard/employees/[id]/_apiMapping";
import { formFromEmployee, statutoryOf, withFixedDetails, type EditRecordForm, type EditableEmployee, type EditableProfile } from "@/app/dashboard/employees/_components/editRecordForm";

type ListName = "familyEntries" | "nomineeEntries" | "assetEntries" | "educationEntries" | "experienceEntries";
/** The sections that need the onboarding permission; without it they cannot be read, so they are not offered for editing. */
export type EditSection = "family" | "assets" | "education";

const EMPTY_CONFIG: EducationExperienceFieldConfigResponse = { education: [], experience: [] };

const listUrls = (uuid: string): Record<ListName, string> => ({
  familyEntries: API.onboarding.employees.family(uuid), nomineeEntries: API.onboarding.employees.nominees(uuid),
  assetEntries: API.onboarding.employees.assets(uuid), educationEntries: API.onboarding.employees.education(uuid),
  experienceEntries: API.onboarding.employees.experience(uuid),
});
const SECTION_OF: Record<ListName, EditSection> = {
  familyEntries: "family", nomineeEntries: "family", assetEntries: "assets", educationEntries: "education", experienceEntries: "education",
};

const isRefused = (err: unknown): boolean => parseApiError(err, "").status === 403;

/** Adds the lists to the form and says which sections this person may not read. Any other failure is passed on. */
async function addLists(form: EditRecordForm, uuid: string): Promise<EditSection[]> {
  const hidden = new Set<EditSection>();
  await Promise.all(Object.entries(listUrls(uuid)).map(async ([name, url]) => {
    const list = name as ListName;   // the keys of listUrls()
    try {
      const { data } = await clientApi.get<{ data: never[] }>(url);
      form[list] = data.data ?? [];
    } catch (err: unknown) {
      if (!isRefused(err)) throw err;
      hidden.add(SECTION_OF[list]);
    }
  }));
  return [...hidden];
}

/** The current pay, or blank when there is none or this person may not see it. */
async function addPay(form: EditRecordForm, uuid: string): Promise<void> {
  try {
    const { data } = await clientApi.get<{ data: EmployeeSalaryConfig[] }>(API.payroll.employeeSalaryHistory(uuid));
    const current = (data.data ?? []).find(entry => entry.is_active);
    if (!current) return;
    form.employment = { ...form.employment, annual_ctc: String(Math.round(Number(current.annual_ctc))), salary_structure: current.salary_structure ?? "" };
  } catch (err: unknown) {
    if (!isRefused(err)) throw err;
  }
}

/** Optional labels and extra questions for education and experience; the built-in ones are used without them. */
async function loadFieldConfig(): Promise<EducationExperienceFieldConfigResponse> {
  try {
    const { data } = await clientApi.get<{ data: EducationExperienceFieldConfigResponse }>(API.onboarding.educationExperienceFieldConfig);
    return data.data ?? EMPTY_CONFIG;
  } catch {
    return EMPTY_CONFIG;
  }
}

function documentsOf(record: EditableEmployee): HireDocument[] {
  return (record.documents ?? []).map(entry => ({
    id: String(entry.id), document_type: entry.document_type, document_type_display: entry.document_type_display, entry_ref: "",
    file_name: entry.file_name, file_size: entry.file_size, uploaded_at: entry.uploaded_at,
    file_url: entry.file || undefined,   // the signed link the profile page's Preview uses too
  }));
}

interface Loaded { record: EditableEmployee; form: EditRecordForm; hiddenSections: EditSection[]; fieldConfig: EducationExperienceFieldConfigResponse }

async function loadEverything(employeeId: string): Promise<Loaded> {
  const { data } = await clientApi.get<{ data: ApiEmployee }>(API.employees.detail(employeeId));
  const record: EditableEmployee = data.data;
  const form = formFromEmployee(record);
  const [hiddenSections, , fieldConfig] = await Promise.all([addLists(form, record.uuid), addPay(form, record.uuid), loadFieldConfig()]);
  return { record, form, hiddenSections, fieldConfig };
}

export function useEditRecordForm(employeeId: string) {
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [attempts, setAttempts] = useState(0);
  const [form, setForm] = useState<EditRecordForm | null>(null);
  /** The record as the server holds it: what "unsaved changes" and a save compare with. */
  const [baseline, setBaseline] = useState<EditRecordForm | null>(null);
  const [documents, setDocuments] = useState<HireDocument[]>([]);

  useEffect(() => {
    let isCurrent = true;
    loadEverything(employeeId).then(answer => {
      if (!isCurrent) return;
      setLoaded(answer);
      setForm(answer.form);
      setBaseline(answer.form);
      setDocuments(documentsOf(answer.record));
    }).catch((err: unknown) => {
      if (isCurrent) setLoadError(parseApiError(err, tr("The employee's record could not be loaded.")).message);
    });
    return () => { isCurrent = false; };
  }, [employeeId, attempts]);

  const retry = useCallback(() => { setLoadError(null); setAttempts(count => count + 1); }, []);
  const update = useCallback((change: (form: EditRecordForm) => EditRecordForm) => setForm(held => (held ? change(held) : held)), []);
  const refreshDocuments = useCallback(async () => {
    const { data } = await clientApi.get<{ data: ApiEmployee }>(API.employees.detail(employeeId));
    setDocuments(documentsOf(data.data));
  }, [employeeId]);

  /** After a change that has its own form (the position, the name): shows the new record and keeps everything typed here. */
  const before = loaded?.record ?? null;
  const refreshRecord = useCallback(async () => {
    try {
      const { data } = await clientApi.get<{ data: ApiEmployee }>(API.employees.detail(employeeId));
      const record: EditableEmployee = data.data;
      const refreshed = (held: EditRecordForm | null) => (held ? withFixedDetails(held, record, before) : held);
      setLoaded(held => (held ? { ...held, record } : held));
      setBaseline(refreshed);
      setForm(refreshed);
    } catch {
      // The change itself is stored; the old position or name stays on screen until the form is opened again.
    }
  }, [employeeId, before]);

  /** Details accepted from a document are stored already: they become what is on record, and everything else typed here stays. */
  const takeReadDetails = useCallback((profile: EditableProfile, fields: string[]) => {
    const stored = Object.fromEntries(Object.entries(statutoryOf(profile)).filter(([field]) => fields.includes(field)));
    const withStored = (held: EditRecordForm | null) => (held ? { ...held, statutory: { ...held.statutory, ...stored } } : held);
    setLoaded(held => (held ? { ...held, record: { ...held.record, profile } } : held));
    setBaseline(withStored);
    setForm(withStored);
  }, []);

  return {
    record: loaded?.record ?? null, hiddenSections: loaded?.hiddenSections ?? [], fieldConfig: loaded?.fieldConfig ?? EMPTY_CONFIG,
    loadError, retry, form, setForm, update, baseline, setBaseline, documents, refreshDocuments, refreshRecord, takeReadDetails,
  };
}
