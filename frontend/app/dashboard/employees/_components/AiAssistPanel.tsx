"use client";

// "AI Assist" of the Employee Directory: a question in plain words becomes the directory's own filters. Rules only, no AI service is
// called. It says what it understood and how many employees match before anything is applied.

import { useMemo, useState } from "react";
import Modal from "@/components/Modal";
import { useAssistAnswer } from "@/hooks/useAssistAnswer";
import { useT } from "@/hooks/useI18n";
import type { AssistAnswer, AssistReading } from "@/lib/employeeAssist";
import { columnLabel, filterValueText, OPERATOR_LABEL, type FieldsByKey } from "@/lib/employeeDirectory";
import { STATUS_FILTERS } from "@/lib/employeeDirectoryToolbar";
import { UNASSIGNED_EMPLOYMENT_TYPE } from "@/lib/employmentType";
import { parseEmployeeQuery } from "@/lib/employeeQueryParser";

interface Props {
  departments: string[];
  branches: string[];
  fields: FieldsByKey;
  onClose: () => void;
  onApply: (reading: AssistReading) => void;
}

type Translate = ReturnType<typeof useT>;

/** What was understood, one line per filter, in the words of the toolbar and the filter chips. */
function understood({ toolbar, search, filters }: AssistReading, fields: FieldsByKey, t: Translate): string[] {
  const { status, dept, branch, employmentType, accountAccess } = toolbar;
  const named: [string, string | false][] = [
    ["Status", status !== "all" && t(STATUS_FILTERS.find(option => option.value === status)?.label ?? status)],
    ["Department", dept !== "all" && dept],
    ["Location", branch !== "all" && branch],
    ["Employee Type", employmentType !== "all" && t(employmentType === UNASSIGNED_EMPLOYMENT_TYPE ? "Not assigned" : employmentType)],
    ["Account Status", accountAccess !== "all" && t(accountAccess === "disabled" ? "Disabled" : "Enabled")],
    ["Name, ID or email", search !== "" && `"${search}"`],
  ];
  return [
    ...named.flatMap(([label, value]) => (value ? [`${t(label)}: ${value}`] : [])),
    ...filters.map(filter => `${t(columnLabel(filter.field, fields))} ${t(OPERATOR_LABEL[filter.op])} ${filterValueText(filter, fields.get(filter.field), t)}`.trim()),
  ];
}

/** Questions that work with this company's own departments and locations. */
function examplesFor(departments: string[], branches: string[]): { text: string; name: string }[] {
  return [
    { text: "employees who joined this month", name: "" },
    ...departments.slice(0, 1).map(name => ({ text: "permanent employees in {name}", name })),
    ...branches.slice(0, 1).map(name => ({ text: "active employees at {name}", name })),
    { text: "employees on notice", name: "" },
  ];
}

function Understood({ answer, fields }: { answer: AssistAnswer | null; fields: FieldsByKey }) {
  const t = useT();
  if (!answer) return <div style={{ fontSize: 12.5, color: "var(--on-variant)" }}>{t("Checking…")}</div>;
  const lines = understood(answer.reading, fields, t);
  return (
    <>
      <div style={{ marginBottom: 6, fontSize: 12.5, fontWeight: 600, color: answer.count === 0 ? "var(--error)" : "var(--on-bg)" }}>
        {answer.count === null && t("The number of matching employees could not be checked. You can still apply the filters.")}
        {answer.count === 0 && t("No employee matches this. Try a name, an employee ID, a department or a location.")}
        {answer.count !== null && answer.count > 0 && t("Matching employees: {count}", { count: answer.count })}
      </div>
      <ul style={{ margin: 0, paddingLeft: 18, fontSize: 12.5, color: "var(--on-bg)" }}>
        {lines.length > 0 ? lines.map(line => <li key={line}>{line}</li>) : <li>{t("All")} {t("employees")}</li>}
      </ul>
    </>
  );
}

export default function AiAssistPanel({ departments, branches, fields, onClose, onApply }: Props) {
  const t = useT();
  const [question, setQuestion] = useState("");
  const [isApplying, setIsApplying] = useState(false);
  const query = useMemo(
    () => (question.trim() ? parseEmployeeQuery(question, { departments, branches, fields, today: new Date() }) : null),
    [question, departments, branches, fields],
  );
  const { answer, ask } = useAssistAnswer(query);

  async function apply() {
    if (!query || isApplying) return;
    setIsApplying(true);
    const found = await ask();
    setIsApplying(false);
    if (!found || found.count === 0) return;   // the panel says that nobody matches; an empty table would not
    onApply(found.reading);
    onClose();
  }

  return (
    <Modal
      title={<><i className="ti ti-sparkles" style={{ color: "var(--primary)" }} aria-hidden="true" /> {t("AI Assist")}</>}
      onClose={onClose} scrollBody
      footer={
        <>
          <button type="button" className="btn btn-ghost" onClick={onClose}>{t("Cancel")}</button>
          <button type="button" className="btn btn-filled" onClick={apply} disabled={!query || isApplying || answer?.count === 0}>
            {isApplying ? t("Applying…") : t("Apply filters")}
          </button>
        </>
      }
    >
      <p style={{ fontSize: 12.5, color: "var(--on-variant)", marginBottom: 12 }}>
        {t("Say in English who you are looking for: a status, an employment type, a department, a location, when they joined, a position or a name. It uses the directory's own filters, not an external AI service.")}
      </p>
      <textarea
        className="field-input" rows={2} autoFocus maxLength={200} aria-label={t("Who are you looking for?")}
        placeholder={t("e.g. permanent employees who joined this month")} value={question} onChange={event => setQuestion(event.target.value)}
        onKeyDown={event => {
          if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing) return;
          event.preventDefault();
          void apply();
        }}
      />
      <div style={{ marginTop: 8, display: "flex", flexWrap: "wrap", gap: 6 }}>
        {examplesFor(departments, branches).map(({ text, name }) => (
          <button key={text} type="button" className="btn btn-ghost btn-sm" onClick={() => setQuestion(text.replace("{name}", name))}>
            {t(text, { name })}
          </button>
        ))}
      </div>
      {/* The space is kept free before there is an answer, so the button below never moves away from under the pointer. */}
      <div style={{ marginTop: 16, minHeight: 104 }} aria-live="polite">
        {query && (
          <div style={{ padding: "12px 14px", borderRadius: 10, background: "var(--bg-low)" }}>
            <div style={{ fontSize: 11, fontWeight: 700, letterSpacing: "0.04em", color: "var(--on-variant)", marginBottom: 6 }}>{t("DETECTED")}</div>
            <Understood answer={answer} fields={fields} />
          </div>
        )}
      </div>
    </Modal>
  );
}
