"use client";

// The maintenance page's side of "(+) Add": this tab was opened from a form that waits in another tab. Once the record is saved
// (and nothing is still saving) the tab closes itself, which brings the person back to their form exactly as they left it.

import { useCallback, useEffect, useState } from "react";
import { isMasterKind, MASTER_DATA, MASTER_DATA_PARAM, type MasterKind } from "@/lib/masterData";
import { onMasterDataCreated } from "@/lib/masterDataEvents";
import { writeState } from "@/lib/masterDataWrites";

/** Time to read "Saved" (or press "Stay here") before the tab closes. */
export const RETURN_DELAY_MS = 2500;
const CHECK_EVERY_MS = 250;
// window.close() is ignored by the browser in some cases; if this tab is still here after that, say how to go back.
const CLOSE_GRACE_MS = 400;

export const RETURN_BAR_CLASS = "master-return";

export type ReturnPhase = "adding" | "returning" | "saved" | "cannotClose" | "hidden";

/** True while the tab holding the form is still open. */
function isFormStillOpen(): boolean {
  const opener: unknown = window.opener;
  return typeof opener === "object" && opener !== null && "closed" in opener && opener.closed === false;
}

export function useMasterDataReturn() {
  const [kind, setKind] = useState<MasterKind | null>(null);
  const [phase, setPhase] = useState<ReturnPhase>("hidden");

  // Read once: the pages drop or change the address's parameters as the person works, the reason this tab was opened stays.
  useEffect(() => {
    const wanted = new URLSearchParams(window.location.search).get(MASTER_DATA_PARAM);
    if (!isMasterKind(wanted) || !isFormStillOpen()) return;
    setKind(wanted);
    setPhase("adding");
  }, []);

  useEffect(() => {
    if (!kind) return;
    return onMasterDataCreated((created, isHere) => {
      if (!isHere || created !== kind) return;
      setPhase(current => (current === "hidden" ? current : MASTER_DATA[kind].returnsAfterSave ? "returning" : "saved"));
    });
  }, [kind]);

  const goBack = useCallback(() => {
    window.close();
    window.setTimeout(() => setPhase("cannotClose"), CLOSE_GRACE_MS);
  }, []);

  useEffect(() => {
    if (phase !== "returning") return;
    const timer = window.setInterval(() => {
      const state = writeState(RETURN_DELAY_MS);
      if (state === "busy") return;
      window.clearInterval(timer);
      // A follow-up save on the page went wrong (or the form's tab was closed meanwhile): stay, so the message can be read.
      if (state === "failed" || !isFormStillOpen()) setPhase("saved");
      else goBack();
    }, CHECK_EVERY_MS);
    return () => window.clearInterval(timer);
  }, [phase, goBack]);

  // Someone who goes on working here (the page often opens the new record's details) is not taken away.
  useEffect(() => {
    if (phase !== "returning") return;
    const keepOpen = (event: Event) => {
      if (event.target instanceof Element && event.target.closest(`.${RETURN_BAR_CLASS}`)) return;   // its own buttons decide
      setPhase("saved");
    };
    window.addEventListener("pointerdown", keepOpen, true);
    window.addEventListener("keydown", keepOpen, true);
    return () => {
      window.removeEventListener("pointerdown", keepOpen, true);
      window.removeEventListener("keydown", keepOpen, true);
    };
  }, [phase]);

  const stay = useCallback(() => setPhase("saved"), []);
  const dismiss = useCallback(() => setPhase("hidden"), []);
  return { kind, phase, goBack, stay, dismiss };
}
