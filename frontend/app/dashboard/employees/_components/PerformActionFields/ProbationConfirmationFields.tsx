"use client";

// The extra fields of "Confirmation · Probation completed": the salary, its live breakup from payroll, the internship dates when the
// record has none, everything that blocks the confirmation, and the documents as they will be sent.

import { useT } from "@/hooks/useI18n";
import DateInput from "@/components/shared/DateInput";
import { useToast } from "@/components/ToastProvider";
import { DOCUMENT_LABELS } from "@/lib/confirmation";
import { formatRecordDate } from "@/lib/performAction";
import type { ProbationConfirmation } from "@/hooks/useProbationConfirmation";
import type { ConfirmationDocument } from "@/types/confirmation";
import ConfirmationBreakupTable from "./ConfirmationBreakupTable";

interface Props {
  confirmation: ProbationConfirmation;
  annualCtc: string;
  setAnnualCtc: (value: string) => void;
  effectiveFrom: string;
}

function Problems({ problems }: { problems: string[] }) {
  const t = useT();
  return (
    <div className="note warn" role="alert">
      <div>
        <b>{t("This employee cannot be confirmed yet")}</b>
        <ul style={{ margin: "4px 0 0", paddingLeft: 18, listStyle: "disc" }}>{problems.map(problem => <li key={problem}>{problem}</li>)}</ul>
      </div>
    </div>
  );
}

/** Only for an intern whose record has no internship dates: without them there is nothing to print on the certificate. */
function InternshipDates({ confirmation, effectiveFrom }: { confirmation: ProbationConfirmation; effectiveFrom: string }) {
  const t = useT();
  return (
    <>
      <div className="g2">
        <div className="f">
          <label htmlFor="confirm-internship-start">{t("Internship from")}</label>
          <DateInput id="confirm-internship-start" value={confirmation.internshipStart} max={effectiveFrom} onChange={confirmation.setInternshipStart} className="finput" />
        </div>
        <div className="f">
          <label htmlFor="confirm-internship-end">{t("Internship to")}</label>
          <DateInput id="confirm-internship-end" value={confirmation.internshipEnd} max={effectiveFrom} onChange={confirmation.setInternshipEnd} className="finput" />
        </div>
      </div>
      <div className="hint">{t("This intern's record has no internship dates. Enter both dates to send the internship certificate too. Without them only the offer letter is sent.")}</div>
    </>
  );
}

function PreviewDocuments({ confirmation, documents }: { confirmation: ProbationConfirmation; documents: ConfirmationDocument[] }) {
  const t = useT();
  const { showToast } = useToast();

  async function open(kind: ConfirmationDocument) {
    const problem = await confirmation.previewDocument(kind, t("The preview could not be drawn."));
    if (problem) showToast(problem, "error");
  }

  return (
    <div className="f">
      <label>{t("Preview documents")}</label>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        {documents.map(kind => (
          <button key={kind} type="button" className="rvbtn" disabled={!confirmation.isReady || confirmation.openingDocument !== null} onClick={() => open(kind)}>
            <i className="ti ti-eye" aria-hidden="true" /> {confirmation.openingDocument === kind ? t("Opening…") : t(DOCUMENT_LABELS[kind])}
          </button>
        ))}
      </div>
    </div>
  );
}

export default function ProbationConfirmationFields({ confirmation, annualCtc, setAnnualCtc, effectiveFrom }: Props) {
  const t = useT();
  const { details, plan } = confirmation;
  if (confirmation.loadError) return <div className="note warn" role="alert">{confirmation.loadError}</div>;
  if (confirmation.isLoading || !details) return <div className="hint">{t("Loading…")}</div>;
  if (details.is_confirmed) {
    return <div className="note warn" role="alert">{t("This employee is already confirmed and permanent. To change the salary, choose the action Pay change.")}</div>;
  }
  if (!details.can_apply) {
    return <div className="note warn" role="alert">{t("Confirming after probation also sets the salary. It needs permission to confirm employees and to view and edit salaries, and nobody can confirm themselves.")}</div>;
  }
  const planned = details.confirmation?.status === "scheduled" ? details.confirmation : null;
  return (
    <>
      {planned && <div className="note">{t("Already planned for {date}. If you apply this now, it takes the place of that plan.", { date: formatRecordDate(planned.effective_date) })}</div>}
      <div className="g3">
        <div className="f">
          <label htmlFor="confirm-ctc">{t("Annual CTC (₹)")} <span className="req">*</span></label>
          <input id="confirm-ctc" type="number" min={1} step={1000} value={annualCtc} onChange={event => setAnnualCtc(event.target.value)} className="finput" placeholder={t("e.g. 900000")} />
        </div>
        <div className="f">
          <label htmlFor="confirm-structure">{t("Salary structure")} <span className="req">*</span></label>
          <select id="confirm-structure" value={confirmation.structureId} onChange={event => confirmation.setStructure(event.target.value)} className="finput" style={{ cursor: "pointer" }}>
            {!confirmation.structureId && <option value="">{t("Choose a salary structure")}</option>}
            {details.structures.map(structure => <option key={structure.id} value={structure.id}>{structure.name}</option>)}
          </select>
        </div>
        <div className="f">
          <label htmlFor="confirm-designation">{t("Designation")}</label>
          <input id="confirm-designation" className="finput auto" value={details.designation || "—"} disabled readOnly />
        </div>
      </div>
      <div className="hint">{t("The designation comes from the position. To change it, use Change position on the employee's record first.")}</div>
      {confirmation.needsInternshipDates && <InternshipDates confirmation={confirmation} effectiveFrom={effectiveFrom} />}

      {confirmation.isCalculating && <div className="hint" role="status">{t("Calculating the salary…")}</div>}
      {confirmation.planError && <div className="note warn" role="alert">{confirmation.planError}</div>}
      {plan && plan.problems.length > 0 && <Problems problems={plan.problems} />}
      {plan?.warnings.map(warning => <div className="hint" key={warning}>{warning}</div>)}
      {plan?.breakup && (
        <>
          <div className="sechead">{t("SALARY BREAKUP")}</div>
          <ConfirmationBreakupTable breakup={plan.breakup} />
        </>
      )}
      <PreviewDocuments confirmation={confirmation} documents={plan?.documents ?? ["letter"]} />
    </>
  );
}
