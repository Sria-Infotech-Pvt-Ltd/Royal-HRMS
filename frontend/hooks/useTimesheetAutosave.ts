"use client";

import { useEffect, useRef, useState } from "react";
import type { SaveState } from "@/components/timesheet/TimesheetProgress";

const AUTOSAVE_AFTER_MS = 2500;

interface Options {
  /** The request body for what is on screen, as JSON: changes whenever the person changes anything. */
  snapshot: string;
  /** What the server already holds, as JSON. */
  savedSnapshot: string;
  isEnabled: boolean;
  save: () => Promise<boolean>;
  /** Called after a successful autosave with the snapshot that was saved. */
  onSaved: (snapshot: string) => void;
}

/**
 * Saves the draft by itself a moment after the person stops typing, so closing the tab loses nothing. It never submits, never
 * runs for an invalid grid (`isEnabled` false) or a read-only sheet, and a failure only shows a note: the explicit Save draft
 * button still works and lists the server's reasons.
 */
export function useTimesheetAutosave({ snapshot, savedSnapshot, isEnabled, save, onSaved }: Options): SaveState {
  const [state, setState] = useState<SaveState>("idle");
  const saveRef = useRef(save);
  const onSavedRef = useRef(onSaved);
  useEffect(() => { saveRef.current = save; onSavedRef.current = onSaved; });

  useEffect(() => {
    if (!isEnabled || snapshot === savedSnapshot) return;
    const timer = window.setTimeout(async () => {
      setState("saving");
      const isSaved = await saveRef.current();
      if (isSaved) onSavedRef.current(snapshot);
      setState(isSaved ? "saved" : "failed");
    }, AUTOSAVE_AFTER_MS);
    return () => window.clearTimeout(timer);
  }, [snapshot, savedSnapshot, isEnabled]);

  return state;
}
