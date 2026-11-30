"use client";

import { useState } from "react";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";

export const SIGN_OUT_EVERYONE_CONFIRMATION = "SIGN OUT EVERYONE";

interface SignOutEveryoneResult { accounts: number; sessions_ended: number }

/** Breach response: end every open session (backend apps/accounts/views/security.py). Needs settings.edit; audit-logged. */
export function useSignOutEveryone() {
  const [isWorking, setIsWorking] = useState(false);
  const [result, setResult] = useState<SignOutEveryoneResult | null>(null);
  const [problem, setProblem] = useState("");

  async function signOutEveryone(confirmation: string, reason: string) {
    setIsWorking(true);
    setProblem("");
    try {
      const { data } = await clientApi.post<{ data: SignOutEveryoneResult }>(API.auth.signOutEveryone, { confirmation, reason });
      setResult(data.data);
    } catch (caught) {
      // clientApi rejects with { message } (see lib/clientApi.ts); fall back to a plain sentence for anything else.
      const message = caught instanceof Object && "message" in caught && typeof caught.message === "string" ? caught.message : "";
      setProblem(message || "Could not sign everyone out. Please try again.");
    } finally {
      setIsWorking(false);
    }
  }

  return { isWorking, result, problem, signOutEveryone };
}
