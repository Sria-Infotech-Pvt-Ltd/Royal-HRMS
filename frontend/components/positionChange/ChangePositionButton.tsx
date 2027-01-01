"use client";

// "Change position" on the employee record, for the employee's own reporting manager, a superuser and whoever an administrator allowed to
// (the server decides who that is). While another request for this employee is open, the button waits and says which one.

import { useState } from "react";
import { useT } from "@/hooks/useI18n";
import type { PositionChangeState } from "@/types/positionChange";
import PositionChangeFormModal, { OpenRequestNote } from "./PositionChangeFormModal";

interface Props {
  employeeCode: string;
  state: PositionChangeState;
  onSaved: () => void;
}

export default function ChangePositionButton({ employeeCode, state, onSaved }: Props) {
  const t = useT();
  const [isOpen, setIsOpen] = useState(false);
  if (!state.can_raise) return null;
  return (
    <>
      <button className="rvbtn" type="button" disabled={state.open_request !== null} onClick={() => setIsOpen(true)}>
        <i className="ti ti-replace" aria-hidden /> {t("Change position")}
      </button>
      {state.open_request && <div style={{ flexBasis: "100%", order: 1 }}><OpenRequestNote openRequest={state.open_request} /></div>}
      {isOpen && <PositionChangeFormModal employeeCode={employeeCode} onClose={() => setIsOpen(false)} onSaved={onSaved} />}
    </>
  );
}
