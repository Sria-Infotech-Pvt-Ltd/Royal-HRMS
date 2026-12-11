"use client";

import { useRouter } from "next/navigation";
import Modal from "@/components/Modal";
import type { TrainingBlockCourse } from "@/types/attendance";

const fmt = (iso: string) =>
  new Date(`${iso}T00:00:00`).toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" });

function assessmentLabel(c: TrainingBlockCourse): string {
  if (!c.assessment_required) return "No assessment";
  if (c.status === "failed") return "Failed — attempts used up";
  if (c.assessment_passed) return "Passed";
  if (c.assessment_passed === false) return "Not passed yet";
  return "Pending";
}

/** Clock-in refused because mandatory training ("Block Clock-in Until Completion") is
 *  past its due date. Shown before any camera / location step, and when the server refuses. */
export default function TrainingBlockedModal({ courses, onClose }: {
  courses: TrainingBlockCourse[] | null;
  onClose: () => void;
}) {
  const router = useRouter();
  if (!courses?.length) return null;
  return (
    <Modal
      title={<span><i className="ti ti-school" style={{ color: "var(--error)", marginRight: 6 }} />Complete your training to clock in</span>}
      onClose={onClose}
      maxWidth="min(520px, 94vw)"
      zIndex={1010}
      footer={<>
        <button className="btn btn-ghost" onClick={onClose}>Close</button>
        <button className="btn btn-filled" onClick={() => { onClose(); router.push("/dashboard/my-learning"); }}>
          <i className="ti ti-arrow-right" /> Go to My Learning
        </button>
      </>}
    >
      <p style={{ fontSize: 13.5, marginBottom: 12 }}>
        Clock-in is blocked because {courses.length === 1 ? "this mandatory training is" : "these mandatory trainings are"} past
        the due date and not completed. Clock-in is allowed again as soon as {courses.length === 1 ? "it is" : "all are"} completed
        {courses.some(c => c.assessment_required) ? " (including passing the assessment)" : ""}.
      </p>
      <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
        {courses.map(c => (
          <div key={c.assignment_id} style={{ border: "1px solid var(--outline-v)", borderRadius: 8, padding: "10px 12px" }}>
            <div style={{ fontWeight: 600, fontSize: 14 }}>{c.course_title}</div>
            <div style={{ fontSize: 12, color: "var(--on-variant)", marginTop: 2 }}>
              Due {fmt(c.due_date)} · Assessment: {assessmentLabel(c)}
            </div>
            <div style={{ fontSize: 12.5, marginTop: 4 }}>{c.reason}</div>
          </div>
        ))}
      </div>
      <p style={{ fontSize: 12, color: "var(--on-variant)", marginTop: 12 }}>
        Clock-out is never blocked. If you think this is wrong, contact HR.
      </p>
    </Modal>
  );
}
