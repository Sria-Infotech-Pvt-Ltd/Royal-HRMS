"use client";

// Payroll → run → employee: the employee's saved payslip, read-only.
// GET /payroll/payslips/<id>/ (payroll.view; HR sees any payslip in scope,
// an employee only their own). Amounts are the saved payslip values — nothing
// is recalculated. Print uses the browser's print dialog ("Save as PDF").

import { use, useState } from "react";
import { useRouter } from "next/navigation";
import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import { downloadPayslipPdf } from "@/lib/downloadFile";
import { useToast } from "@/components/ToastProvider";
import PayslipDocument, { fmtDate, type PayslipCompany, type PayslipStripCell } from "@/components/payroll/PayslipDocument";
import WageSlipDocument from "@/components/payroll/WageSlipDocument";
import TabularPayslipDocument from "@/components/payroll/TabularPayslipDocument";
import PrintCopy from "@/components/payroll/PayslipPrint";
import { acknowledgementLabel, type EmployeePayslip } from "@/types/payroll";

const STATUS_LABEL: Record<string, string> = {
  draft: "Draft", sent: "Sent", acknowledged: "Acknowledged", queried: "Queried", resolved: "Resolved", paid: "Paid",
};

export default function PayslipViewPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const router = useRouter();
  const { showToast } = useToast();
  const [downloading, setDownloading] = useState(false);
  const { data: slip, loading, error } = useFetch<EmployeePayslip>(API.payroll.payslip(id));
  const { data: company } = useFetch<PayslipCompany>(API.settings.company);

  if (loading) {
    return (
      <div className="empty-state">
        <i className="ti ti-loader-2 animate-spin text-2xl" />
        <div className="empty-state-desc mt-2">Loading payslip…</div>
      </div>
    );
  }
  if (error || !slip) {
    return (
      <div>
        <div className="alert alert-error"><i className="ti ti-alert-circle" /> {error || "Payslip not found."}</div>
        <button className="btn btn-ghost" onClick={() => router.back()}><i className="ti ti-arrow-left" /> Back</button>
      </div>
    );
  }

  const isPaid = slip.status === "paid";
  const zeroPay = Number(slip.gross_earnings) <= 0 && Number(slip.net_pay) <= 0 && Number(slip.annual_ctc) > 0;
  // Letterhead as printed when the payslip was processed (logo / phone stay live).
  const header = company && slip.company_header ? { ...company, ...slip.company_header } : company;
  const doc = slip.payslip_template === "wage_slip" ? (
    <WageSlipDocument slip={slip} company={company} />
  ) : slip.payslip_template === "tabular" ? (
    <TabularPayslipDocument slip={slip} company={company} />
  ) : (
    <PayslipDocument
      slip={slip}
      company={header}
      strip={[
        ["Employee", slip.employee_name || "—"],
        ["Employee ID", slip.employee_id_code || "—"],
        ["Department", slip.department || "—", "department"],
        ["Branch", slip.branch || "—", "branch"],
        ...(slip.designation ? [["Designation", slip.designation, "designation"] as PayslipStripCell] : []),
        ...(slip.uan_display ? [["UAN", slip.uan_display, "uan"] as PayslipStripCell] : []),
        ...(slip.esic_display ? [["ESIC No.", slip.esic_display, "esic_number"] as PayslipStripCell] : []),
      ]}
      netLabel={isPaid ? "Net Salary Paid" : "Net Salary"}
      netSubline={isPaid && slip.paid_at
        ? `Paid on ${fmtDate(slip.paid_at)}`
        : `Pay date ${fmtDate(slip.pay_date)} · ${STATUS_LABEL[slip.status] ?? slip.status}`}
    />
  );

  return (
    <div className="flex flex-col gap-4">
      <div className="page-header">
        <div>
          <div className="page-title">Payslip — {slip.employee_name}</div>
          <div className="page-sub">
            {slip.employee_id_code} · {fmtDate(slip.cycle_start)} – {fmtDate(slip.cycle_end)} ·{" "}
            <span className={`badge ${isPaid ? "badge-success" : "badge-neutral"}`}>{acknowledgementLabel(slip) ?? STATUS_LABEL[slip.status] ?? slip.status}</span>
            {slip.acknowledged_at && (
              <span style={{ marginLeft: 6, fontSize: 12, color: "var(--on-variant)" }}>
                {new Date(slip.acknowledged_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" })}
              </span>
            )}
          </div>
        </div>
        <div className="page-actions">
          <button className="btn btn-ghost" onClick={() => router.push(`/dashboard/payroll/runs/${slip.cycle}`)}>
            <i className="ti ti-arrow-left" /> Payroll run
          </button>
          {slip.payslip_pdf && (
            <button className="btn btn-ghost" disabled={downloading} onClick={async () => {
              setDownloading(true);
              const res = await downloadPayslipPdf(slip);
              setDownloading(false);
              if (!res.success) showToast("Could not download the PDF. Please try again.", "error");
            }}>
              <i className="ti ti-download" /> {downloading ? "Downloading…" : "Download PDF"}
            </button>
          )}
          <button className="btn btn-filled" onClick={() => window.print()} title="Print, or choose “Save as PDF” in the print dialog">
            <i className="ti ti-printer" /> Print / Save PDF
          </button>
        </div>
      </div>

      {zeroPay && (
        <div className="alert alert-warn" style={{ marginBottom: 0 }}>
          <i className="ti ti-alert-triangle" />
          <span>
            This payslip has ₹0 earnings although a CTC of ₹{Number(slip.annual_ctc).toLocaleString("en-IN")}/year is set —
            the employee&apos;s salary components produced no amount. These are the saved figures; they are not recalculated here.
          </span>
        </div>
      )}
      {isPaid && (
        <div style={{ fontSize: 12, color: "var(--on-variant)" }}>
          <i className="ti ti-lock" /> Paid payslip — read-only.
        </div>
      )}
      {slip.identity_is_current && (
        <div className="alert alert-info" style={{ marginBottom: 0 }}>
          <i className="ti ti-info-circle" />
          <span>
            This payslip was generated before employee details were saved with payslips. The department and
            designation shown (and the branch, for a company-wide payroll run) are the employee&apos;s current details,
            not necessarily those at the time of this payroll.
          </span>
        </div>
      )}

      {doc}
      <PrintCopy>{doc}</PrintCopy>
    </div>
  );
}
