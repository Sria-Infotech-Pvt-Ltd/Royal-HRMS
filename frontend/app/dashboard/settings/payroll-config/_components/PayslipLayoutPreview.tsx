"use client";

// Payroll Configuration → Payslip → Preview: each payslip layout filled with
// SAMPLE data (dummy employee and amounts; no payroll data is read or changed),
// with the live company logo / name / address and the Payslip settings as
// currently entered in the form (contact line, UAN / ESIC display, fixed
// deduction rows, saved stamp). Uses the same layout components as real
// payslips, so the preview looks like the real thing.

import { useState } from "react";
import Modal from "@/components/Modal";
import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import PayslipDocument, { type PayslipCompany, type PayslipStripCell } from "@/components/payroll/PayslipDocument";
import WageSlipDocument from "@/components/payroll/WageSlipDocument";
import TabularPayslipDocument from "@/components/payroll/TabularPayslipDocument";
import PrintCopy from "@/components/payroll/PayslipPrint";
import type { PayslipTemplate } from "@/types/payroll";

export type PreviewDisplay = "hidden" | "masked" | "full";

export interface PreviewOptions {
  uan: PreviewDisplay;
  esic: PreviewDisplay;
  fixedRows: string[];
  contactEmail: string;
  contactPhone: string;
  stampUrl: string | null;
  /** Payslip components switched off (as entered on the page). */
  hidden?: string[];
}

const LAYOUT_LABELS: [PayslipTemplate, string][] = [["standard", "Standard"], ["wage_slip", "Wage slip"], ["tabular", "Tabular"]];
const SAMPLE_UAN = "100200300400";
const SAMPLE_ESIC = "3100200300";

function display(value: string, mode: PreviewDisplay): string | null {
  if (mode === "hidden") return null;
  return mode === "masked" ? "*".repeat(value.length - 4) + value.slice(-4) : value;
}

const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

/** Sample payslip for last month: 25 salary days, 3 LOP days, Performance Allowance withheld. */
export function samplePayslip(opts: PreviewOptions, today = new Date()) {
  const start = new Date(today.getFullYear(), today.getMonth() - 1, 1);
  const end = new Date(today.getFullYear(), today.getMonth(), 0);
  const comps = [
    { name: "Basic", role: "basic", monthly: 15000, earned: 13200 },
    { name: "HRA", role: "hra", monthly: 7500, earned: 6600 },
    { name: "Special Allowance", role: "special_allowance", monthly: 3000, earned: 2640 },
    { name: "Performance Allowance", role: "performance", monthly: 3242, earned: 2853 },
  ];
  const bonus = 1100;
  const gross = comps.reduce((a, c) => a + c.earned, 0) + bonus;          // 26,393
  const pf = 1584, pt = 200;
  const net = gross - pf - pt;                                             // 24,609
  const paWithheld = 2853;
  return {
    cycle_start: iso(start), cycle_end: iso(end), pay_date: iso(new Date(today.getFullYear(), today.getMonth(), 7)),
    employee_name: "SAMPLE EMPLOYEE", employee_id_code: "EMP0001", department: "IT",
    designation: "Associate Software Engineer", branch: "Sample Branch", date_of_joining: "2026-04-15",
    pan_number: "ABCDE1234F", account_number_display: "********4529", bank_name: "Sample Bank", principal_employer_name: "", company_header: null,
    uan_display: display(SAMPLE_UAN, opts.uan), esic_display: display(SAMPLE_ESIC, opts.esic),
    fixed_deduction_rows: opts.fixedRows, stamp_url: opts.stampUrl,
    payslip_contact: { email: opts.contactEmail.trim(), phone: opts.contactPhone.trim() },
    payslip_hidden: opts.hidden ?? [],
    basic: "15000.00", hra: "7500.00", special_allowance: "3000.00", other_earnings: { "Performance Allowance": 3242 },
    other_deductions: {}, bonus: bonus.toFixed(2), reimbursements: "0.00", gross_earnings: gross.toFixed(2),
    total_working_days: 25, lop_days: "3", day_breakdown: null, lop_deduction: "0.00",
    pf_employee: pf.toFixed(2), esi_employee: "0.00", pt_deduction: pt.toFixed(2), lwf_employee: "0.00",
    adjustments_earning: "0.00", adjustments_deduction: "0.00", adjustment_items: [],
    total_deductions: (pf + pt).toFixed(2), net_pay: net.toFixed(2),
    proration_method: "component_earned",
    earned_components: comps.map(c => ({ name: c.name, role: c.role, monthly: c.monthly.toFixed(2), earned: c.earned.toFixed(2), prorate: true })),
    pa_withheld: paWithheld.toFixed(2), pa_released: null,
    final_payable: (net - paWithheld).toFixed(2), amount_payable: (net - paWithheld).toFixed(2),
  };
}

export default function PayslipLayoutPreview({ initial, options, onClose }: {
  initial: PayslipTemplate;
  options: PreviewOptions;
  onClose: () => void;
}) {
  const [layout, setLayout] = useState<PayslipTemplate>(initial);
  const { data: company } = useFetch<PayslipCompany>(API.settings.company);
  // As on real payslips: a blank contact number uses the company phone.
  const slip = samplePayslip({ ...options, contactPhone: options.contactPhone.trim() || company?.official_phone || "" });

  const doc = layout === "wage_slip" ? (
    <WageSlipDocument slip={slip} company={company} />
  ) : layout === "tabular" ? (
    <TabularPayslipDocument slip={slip} company={company} />
  ) : (
    <PayslipDocument
      slip={slip}
      company={company}
      strip={[
        ["Employee", slip.employee_name],
        ["Employee ID", slip.employee_id_code],
        ["Department", slip.department, "department"],
        ["Branch", slip.branch, "branch"],
        ["Designation", slip.designation, "designation"],
        ...(slip.uan_display ? [["UAN", slip.uan_display, "uan"] as PayslipStripCell] : []),
        ...(slip.esic_display ? [["ESIC No.", slip.esic_display, "esic_number"] as PayslipStripCell] : []),
      ]}
      netLabel="Net Salary"
      netSubline="Sample payslip"
    />
  );

  return (
    <Modal
      title="Payslip preview — sample data"
      onClose={onClose}
      size="lg"
      footer={
        <>
          <button className="btn btn-ghost" onClick={onClose}>Close</button>
          <button className="btn btn-filled" onClick={() => window.print()} title="Print, or choose “Save as PDF” in the print dialog">
            <i className="ti ti-printer" /> Print / Save PDF
          </button>
        </>
      }
    >
      <div className="flex flex-wrap items-center gap-2 mb-3">
        {LAYOUT_LABELS.map(([value, label]) => (
          <button key={value} className={`btn btn-sm ${layout === value ? "btn-filled" : "btn-ghost"}`} onClick={() => setLayout(value)}>
            {label}
          </button>
        ))}
      </div>
      <div className="alert alert-info" style={{ marginBottom: 12 }}>
        <i className="ti ti-info-circle" />
        <span>
          Dummy employee and amounts (3 LOP days, Performance Allowance withheld) with your company details and the
          settings on this page, including unsaved changes. Nothing is saved. Real payslips use the layout chosen when
          payroll is processed.
        </span>
      </div>
      {/* Shown smaller on screen; Print / Save PDF prints the full-size copy. */}
      <div style={{ zoom: 0.8 }}>{doc}</div>
      <PrintCopy>{doc}</PrintCopy>
    </Modal>
  );
}
