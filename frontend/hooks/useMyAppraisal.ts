import { useCallback, useState } from "react"
import { useFetch } from "@/hooks/useFetch"
import clientApi from "@/lib/clientApi"
import { API } from "@/lib/api/endpoints"
import { tr } from "@/lib/i18n/tr"
import { apiMessage } from "@/lib/performanceHub"
import type { AppraisalGoal, AppraisalReview } from "@/types/appraisal"

/** What the employee records against one assigned goal. */
export type GoalProgress = Pick<AppraisalGoal, "actual_achievement" | "status" | "self_rating" | "outcome_measure" | "evidence_reference" | "self_comments"> & {
  /** As typed; sent as a whole number or null. */
  completion_percent: string
}

/** The cycle-wide part of the self-review. */
export type SelfReflection = Pick<AppraisalReview,
  "key_achievements" | "key_strengths" | "development_areas" | "support_needed" | "next_cycle_goal" | "employee_comments" | "self_rating">

/** The form values for one goal, from the goal as the server holds it. */
export function goalProgress(goal: AppraisalGoal): GoalProgress {
  return {
    actual_achievement: goal.actual_achievement, completion_percent: goal.completion_percent === null ? "" : String(goal.completion_percent),
    status: goal.status, self_rating: goal.self_rating, outcome_measure: goal.outcome_measure,
    evidence_reference: goal.evidence_reference, self_comments: goal.self_comments,
  };
}

export type Notice = { kind: "success" | "error"; text: string } | null

/**
 * The employee's own appraisal (the server's view for them: no confidential remarks, and the evaluation only once
 * published), and everything they do on it: save a draft, submit, upload evidence, acknowledge the outcome.
 */
export function useMyAppraisal() {
  const fetched = useFetch<AppraisalReview | null>(API.performance.myReview)
  const [busy, setBusy] = useState("")
  const [notice, setNotice] = useState<Notice>(null)
  const { refetch } = fetched
  const review = fetched.data && fetched.data.id ? fetched.data : null

  const run = useCallback(async (key: string, work: () => Promise<unknown>, done: string, fallback: string): Promise<boolean> => {
    setBusy(key)
    setNotice(null)
    try {
      await work()
      setNotice({ kind: "success", text: done })
      refetch()
      return true
    } catch (failure: unknown) {
      setNotice({ kind: "error", text: apiMessage(failure, fallback) })
      return false
    } finally {
      setBusy("")
    }
  }, [refetch])

  const saveAll = useCallback(async (reflection: SelfReflection, goals: Record<string, GoalProgress>) => {
    await clientApi.patch(API.performance.myReview, reflection)
    for (const [goalId, progress] of Object.entries(goals)) {
      const percent = Number.parseInt(progress.completion_percent, 10)
      await clientApi.patch(API.performance.myGoalDetail(goalId), { ...progress, completion_percent: Number.isFinite(percent) ? percent : null })
    }
  }, [])

  const saveDraft = (reflection: SelfReflection, goals: Record<string, GoalProgress>) =>
    run("save", () => saveAll(reflection, goals), tr("Draft saved."), tr("Failed to save. Is there an active review cycle?"))

  const submit = (reflection: SelfReflection, goals: Record<string, GoalProgress>) =>
    run("submit", async () => { await saveAll(reflection, goals); await clientApi.post(API.performance.submitMyReview) },
      tr("Self-review submitted. Your reviewer has been notified."), tr("Failed to submit."))

  const acknowledge = (body: { comment: string; disagree: boolean; disagreement_remarks: string }) =>
    review ? run("acknowledge", () => clientApi.post(API.performance.acknowledgeReview(review.id), body), tr("Outcome acknowledged."), tr("Failed to acknowledge outcome.")) : Promise.resolve(false)

  const uploadEvidence = (file: File, goalId: string) => {
    if (!review) return Promise.resolve(false)
    const form = new FormData()
    form.append("file", file)
    if (goalId) form.append("goal", goalId)
    return run("upload", () => clientApi.post(API.performance.reviewAttachments(review.id), form), tr("Evidence uploaded."), tr("The file could not be uploaded."))
  }

  const removeEvidence = (attachmentId: string) =>
    review ? run("remove", () => clientApi.delete(API.performance.reviewAttachmentDetail(review.id, attachmentId)), tr("Evidence removed."), tr("The file could not be removed.")) : Promise.resolve(false)

  return {
    review, isLoading: fetched.loading && !fetched.data, loadError: fetched.error ?? "", busy, notice,
    saveDraft, submit, acknowledge, uploadEvidence, removeEvidence,
  }
}

export type MyAppraisalState = ReturnType<typeof useMyAppraisal>
