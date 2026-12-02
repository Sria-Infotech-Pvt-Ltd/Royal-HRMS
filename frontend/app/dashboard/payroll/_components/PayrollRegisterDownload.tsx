"use client";

import { useState } from "react";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import type { PayrollCycle } from "@/types/payroll";

/** Statuses with saved payslips — the same rule the server applies (as for ECR). */
export const REGISTER_STATUSES = ["payslips_generated", "query_window_open", "paid", "closed"];

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const stamp = (iso: string) => {
  const [y, m, d] = iso.split("-");
  return `${d}${MONTHS[Number(m) - 1] ?? m}${y}`;
};

/** Same name the server sends: Payroll_Register_<Branch>_<start>_to_<end>.xlsx */
export function registerFilename(cycle: Pick<PayrollCycle, "branch_name" | "cycle_start" | "cycle_end">): string {
  const branch = (cycle.branch_name ?? "All Branches").replace(/[^A-Za-z0-9]+/g, "_").replace(/^_+|_+$/g, "") || "Branch";
  return `Payroll_Register_${branch}_${stamp(cycle.cycle_start)}_to_${stamp(cycle.cycle_end)}.xlsx`;
}

/** "Download Payroll Register (Excel)" for one cycle; read-only on the server. */
export default function PayrollRegisterDownload({ cycle, variant = "ghost" }: {
  cycle: Pick<PayrollCycle, "id" | "status" | "branch_name" | "cycle_start" | "cycle_end">;
  variant?: "ghost" | "outline" | "primary";
}) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  if (!REGISTER_STATUSES.includes(cycle.status)) return null;
  const notFinal = cycle.status === "payslips_generated";

  async function download() {
    setBusy(true);
    setErr(null);
    try {
      const response = await clientApi.get(API.payroll.cycleRegister(cycle.id), { responseType: "blob" });
      const url = URL.createObjectURL(response.data as Blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = registerFilename(cycle);
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      URL.revokeObjectURL(url);
    } catch (e: unknown) {
      // A blob response's JSON error body has to be read as text.
      const blob = (e as { response?: { data?: Blob } })?.response?.data;
      let msg: string | undefined;
      if (blob instanceof Blob) {
        try { msg = JSON.parse(await blob.text())?.message; } catch { /* not JSON */ }
      }
      setErr(msg || "Failed to download the payroll register. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 6, alignItems: "flex-start" }}>
      <button className={`btn btn-${variant}`} onClick={download} disabled={busy}
        title="Every saved payslip of this payroll run in one Excel file"
        style={{ display: "flex", alignItems: "center", gap: 6 }}>
        {busy
          ? <><i className="ti ti-loader-2 spin" /> Downloading…</>
          : <><i className="ti ti-table-export" /> Download Payroll Register (Excel)</>}
      </button>
      {notFinal && (
        <span style={{ fontSize: 11.5, color: "var(--warn)", display: "flex", alignItems: "center", gap: 4 }}>
          <i className="ti ti-alert-triangle" /> Not final — payslips are not published yet and may change after Recompute.
        </span>
      )}
      {err && <span style={{ fontSize: 12, color: "var(--error)" }}><i className="ti ti-alert-circle" /> {err}</span>}
    </div>
  );
}
