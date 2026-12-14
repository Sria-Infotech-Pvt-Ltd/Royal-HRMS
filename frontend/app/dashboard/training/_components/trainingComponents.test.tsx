import { beforeEach, describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import type { AssignmentRow, Course, Material, MyTraining } from "@/lib/training";
import {
  assessmentPickerOptions, conversionInProgress, hlsMasterUrl, isExpiredLinkStatus, materialsLeavePrompt, qualityMenu,
  streamingStatus,
} from "@/lib/training";
import { filterSelectOptions, placeSelectPanel } from "@/components/ScrollableSelect";

const fetched: Record<string, unknown> = {};
vi.mock("@/hooks/useFetch", () => ({
  useFetch: (url: string | null) => {
    const key = url ? Object.keys(fetched).sort((a, b) => b.length - a.length).find(k => url.startsWith(k)) : undefined;
    return { data: key ? fetched[key] : null, loading: false, error: null, status: null, refetch: () => {} };
  },
}));
const perms = new Set<string>();
vi.mock("@/hooks/usePermission", () => ({
  usePermission: (p: string) => perms.has(p),
  useAnyPermission: (...p: string[]) => p.some(x => perms.has(x)),
}));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: () => {} }) }));
// Components report results with top-right toasts (components/ToastProvider).
vi.mock("@/components/ToastProvider", () => ({ useToast: () => ({ showToast: () => {} }) }));
vi.mock("@/lib/clientApi", () => ({ default: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), delete: vi.fn() } }));

import { CourseTable, ProgressTable } from "./TrainingTables";
import TrainingPage from "../page";
import MaterialsEditor, { LeaveModal } from "./MaterialsEditor";
import CourseDetailsForm from "./CourseDetailsForm";
import AssignPanel from "./AssignPanel";
import { peopleSummary, previewBlockReason, previewSummary, selectablePeople, type PickerPerson } from "@/lib/training";
import MyLearningPage from "@/app/dashboard/my-learning/page";
import MaterialViewer from "@/app/dashboard/my-learning/_components/MaterialViewer";
import AssessmentPanel from "@/app/dashboard/my-learning/_components/AssessmentPanel";
import { buildNav } from "@/lib/navConfig";
import { moduleForPath } from "@/lib/modules";

const person = { id: "e1", name: "Asha", employee_id: "E1", branch: "North", department: "Sales" };
const course = (over: Partial<Course> = {}): Course => ({
  id: "c1", title: "Safety Basics", description: "", category: "Safety", owner: null, trainer_name: "",
  has_thumbnail: false, duration_minutes: 30, is_mandatory: true, is_active: true, start_date: null, deadline: null,
  assessment: null, auto_assign_new_joiners: false, new_joiner_deadline_days: 30, new_joiner_branches: [],
  new_joiner_departments: [], archived: false, created_at: "2026-11-01", assigned_count: 4, completed_count: 1,
  material_count: 2, materials: [], ...over,
});
const material = (over: Partial<Material> = {}): Material => ({
  id: "m1", title: "Handbook", description: "", material_type: "document", order: 1, is_required: true,
  file_format: "pdf", file_size: 2048, original_name: "h.pdf", provider: "", embed_id: "", external_url: "",
  duration_seconds: null, min_view_seconds: 0, allow_manual_completion: false, is_tracked: false, is_archived: false,
  progress: null, ...over,
});
const row = (over: Partial<AssignmentRow> = {}): AssignmentRow => ({
  id: "a1", employee: person, course_id: "c1", course_title: "Safety Basics", status: "overdue", source: "individual",
  due_date: "2026-11-01", assigned_at: "2026-10-01", started_at: null, completed_at: null, attempts_used: 0,
  best_score_percent: null, assessment_passed: null, progress_percent: 50, ...over,
});

beforeEach(() => {
  for (const k of Object.keys(fetched)) delete fetched[k];
  perms.clear();
});

describe("navigation and routing", () => {
  it("shows Training & Learning only with permission and module", () => {
    const ids = (p: string[], m?: string[]) => buildNav(p, m).filter(e => "id" in e).map(e => (e as { id: string }).id);
    expect(ids(["training.view"], ["training"])).toContain("training");
    expect(ids([], ["training"])).not.toContain("training");
    expect(ids([], ["training"])).toContain("my-learning");
    expect(ids(["training.view"], ["attendance"])).not.toContain("training");
    expect(ids(["training.view"], ["attendance"])).not.toContain("my-learning");
    expect(moduleForPath("/dashboard/training/abc")).toBe("training");
    expect(moduleForPath("/dashboard/my-learning/abc")).toBe("training");
  });
});

describe("HR tables and pages", () => {
  it("lists courses and progress with statuses", () => {
    const html = renderToStaticMarkup(<CourseTable courses={[course(), course({ id: "c2", title: "Old", archived: true })]} onOpen={() => {}} />);
    expect(html).toContain("Safety Basics");
    expect(html).toContain("Mandatory");
    expect(html).toContain("Archived");
    const p = renderToStaticMarkup(<ProgressTable rows={[row(), row({ id: "a2", status: "completed", best_score_percent: 80 })]} showCourse />);
    expect(p).toContain("Overdue");
    expect(p).toContain("80%");
    expect(p).toContain("Sales");
  });

  it("hides create and reports without permission", () => {
    fetched["/training/courses/"] = [course()];
    let html = renderToStaticMarkup(<TrainingPage />);
    expect(html).not.toContain("New Course");
    expect(html).not.toContain("Reports");
    perms.add("training.create").add("training.view_reports");
    html = renderToStaticMarkup(<TrainingPage />);
    expect(html).toContain("New Course");
    expect(html).toContain("Reports");
  });

  it("materials editor is read-only without edit", () => {
    const c = course({ materials: [material(), material({ id: "m2", title: "Talk", material_type: "external_video",
                                                          provider: "vimeo", embed_id: "1" })] });
    const ro = renderToStaticMarkup(<MaterialsEditor course={c} canEdit={false} onChanged={() => {}} />);
    expect(ro).toContain("Handbook");
    expect(ro).not.toContain("Add learning material");
    const rw = renderToStaticMarkup(<MaterialsEditor course={c} canEdit onChanged={() => {}} />);
    expect(rw).toContain("Add learning material");
    expect(rw).toContain("Allow confirmation");                 // untrackable Vimeo
    expect(rw).toContain("Required — must be read to complete the course");
  });

  it("upload form follows the server's video formats", () => {
    const cloud = renderToStaticMarkup(<MaterialsEditor course={course({ materials: [] })} canEdit onChanged={() => {}} />);
    expect(cloud).toContain("MP4, WebM");
    const minio = renderToStaticMarkup(<MaterialsEditor course={course({ materials: [], video_upload: { max_mb: 500,
                                                       formats: ["mp4"] } })} canEdit onChanged={() => {}} />);
    expect(minio).toContain("Upload video");
    expect(minio).not.toContain("MP4, WebM");
  });

  it("HR sees streaming status, Retry only for failed conversions, and a length that differs from the file", () => {
    const vid = (over: Partial<Material>) => material({ material_type: "video", is_tracked: true, video_storage: "minio",
                                                        duration_seconds: 216, ...over });
    const c = course({ materials: [
      vid({ id: "v1", title: "Queued", hls_status: "pending" }),
      vid({ id: "v2", title: "Ready", hls_status: "ready", playback_version: "hls", hls_qualities: ["360p", "480p", "720p"] }),
      vid({ id: "v3", title: "Broken", hls_status: "failed", hls_error: "The video file could not be read." }),
      vid({ id: "v4", title: "Skill Up", hls_status: "ready", playback_version: "mp4", hls_qualities: ["1080p"],
            duration_seconds: 120, detected_duration_seconds: 216, duration_mismatch: true }),
      vid({ id: "v5", title: "Reconverting", hls_status: "processing", playback_version: "mp4", hls_qualities: ["1080p"] }),
    ] });
    const rw = renderToStaticMarkup(<MaterialsEditor course={c} canEdit onChanged={() => {}} />);
    expect(rw).toContain("Optimizing: queued");
    expect(rw).toContain("Streaming (360p, 480p, 720p)");
    expect(rw).toContain("Optimized (1080p)");
    expect(rw).toContain("Optimizing… — plays the optimized version (1080p) meanwhile");
    expect(rw).toContain("Optimization failed — plays the original upload");
    expect(rw).toContain("The video file could not be read.");
    expect(rw.match(/ Retry</g)).toHaveLength(1);                     // only the failed one
    expect(rw).toContain("Length entered 2m · actual 3m 36s");
    expect(rw).toContain("Use 3m 36s");
    const ro = renderToStaticMarkup(<MaterialsEditor course={c} canEdit={false} onChanged={() => {}} />);
    expect(ro).toContain("Optimizing: queued");
    expect(ro).not.toContain(" Retry<");
    expect(ro).not.toContain("Use 3m 36s");
    // A video length is optional when the server reads it from the file.
    const form = renderToStaticMarkup(<MaterialsEditor course={course({ materials: [], video_upload: { max_mb: 500,
      formats: ["mp4"], detects_length: true } })} canEdit onChanged={() => {}} />);
    expect(form).toContain("Add learning material");
  });

  it("HLS helpers", () => {
    expect(hlsMasterUrl("m1")).toBe("/api/training/materials/m1/hls/master.m3u8");
    expect(hlsMasterUrl("m1", 2)).toBe("/api/training/materials/m1/hls/master.m3u8?r=2");
    expect([400, 401, 403, 404, 500, undefined].map(c => isExpiredLinkStatus(c))).toEqual(
      [true, true, true, false, false, false]);
    expect(qualityMenu([{ width: 640, height: 360 }, { width: 854, height: 480 }, { width: 720, height: 1280 }]))
      .toEqual([{ value: -1, label: "Auto" }, { value: 0, label: "360p" }, { value: 1, label: "480p" },
                { value: 2, label: "720p" }]);
    expect(streamingStatus(material({ material_type: "video", video_storage: "cloudinary", hls_status: "" }))).toBeNull();
    expect(streamingStatus(material({ material_type: "document" }))).toBeNull();
    const failedWithCopy = material({ material_type: "video", video_storage: "minio", hls_status: "failed",
                                      playback_version: "mp4", hls_qualities: ["1080p"] });
    expect(streamingStatus(failedWithCopy)).toEqual(
      { label: "Re-optimization failed — still plays the optimized version (1080p)", tone: "error" });
    expect(streamingStatus(material({ material_type: "video", video_storage: "minio", hls_status: "ready",
                                      playback_version: "" }))).toBeNull();     // playback of copies switched off
    expect(conversionInProgress([material({ hls_status: "ready" }), material({ hls_status: "processing" })])).toBe(true);
    expect(conversionInProgress([material({ hls_status: "failed" })])).toBe(false);
  });

  it("Continue and Done & Close are never silently disabled; leaving asks only when needed", () => {
    const empty = renderToStaticMarkup(<MaterialsEditor course={course({ materials: [] })} canEdit onChanged={() => {}}
                                                        onContinue={() => {}} continueLabel="Continue to Assign" onClose={() => {}} />);
    const btn = empty.match(/<button[^>]*>Continue to Assign/)?.[0] ?? "";
    expect(btn).not.toBe("");
    expect(btn).not.toContain("disabled");
    // Read-only: no add form, and the button is not disabled either.
    const ro = renderToStaticMarkup(<MaterialsEditor course={course({ materials: [] })} canEdit={false} onChanged={() => {}}
                                                     onContinue={() => {}} continueLabel="View Progress" />);
    expect(ro).not.toContain("Add learning material");
    expect(ro.match(/<button[^>]*>View Progress/)?.[0] ?? "x").not.toContain("disabled");
    const unsaved = renderToStaticMarkup(<LeaveModal prompt="unsaved" action="continue" busy={false} title="test"
      continueLabel="Continue to Assign" onCancel={() => {}} onLeave={() => {}} onAddThenLeave={() => {}} />)
      .replace(/<!-- -->/g, "").replace(/<\/?b>/g, "").replace(/&#x27;/g, "'");
    expect(unsaved).toContain("“test” has details that haven't been added to the course.");
    // Upload in progress → wait; entered but not added → add / discard; no materials → ask (still allowed).
    expect(materialsLeavePrompt("continue", { dirty: true, busy: true }, 0)).toBe("uploading");
    expect(materialsLeavePrompt("close", { dirty: true, busy: false }, 3)).toBe("unsaved");
    expect(materialsLeavePrompt("continue", { dirty: false, busy: false }, 0)).toBe("empty");
    expect(materialsLeavePrompt("continue", null, 0)).toBe("empty");
    // Nothing pending: leave straight away; closing never requires a material.
    expect(materialsLeavePrompt("continue", { dirty: false, busy: false }, 1)).toBeNull();
    expect(materialsLeavePrompt("close", { dirty: false, busy: false }, 0)).toBeNull();
  });

  it("relabels Required, flags missing video length and honours optional videos", () => {
    const vid = material({ id: "m3", title: "Clip", material_type: "video", is_tracked: true, duration_seconds: null });
    const withQuiz = course({ materials: [material(), vid], assessment: { id: "q", title: "Quiz", pass_percentage: 60 } });
    const html = renderToStaticMarkup(<MaterialsEditor course={withQuiz} canEdit onChanged={() => {}} />);
    expect(html).toContain("Required — must be read before the assessment");
    expect(html).toContain("Required — must be watched before the assessment");
    expect(html).toContain("Set video length");
    const optional = renderToStaticMarkup(<MaterialsEditor course={{ ...withQuiz, videos_optional: true }} canEdit
                                                           onChanged={() => {}} />);
    expect(optional).toContain("Optional (course setting)");
    expect(optional).not.toContain("must be watched before the assessment");
  });

  it("course details offer the optional video watching setting", () => {
    const html = renderToStaticMarkup(<CourseDetailsForm course={course()} canEdit onSaved={() => {}} />);
    expect(html).toContain("Video watching optional");
    const past = renderToStaticMarkup(<CourseDetailsForm course={course({ deadline: "2020-01-01" })} canEdit
                                                         onSaved={() => {}} />);
    expect(past).toContain("This deadline has passed");
  });

  it("only offers assessments to users who may link them", () => {
    fetched["/training/assessments/"] = [{ id: "as1", title: "Safety quiz", questions: 5, pass_percentage: 70 }];
    let html = renderToStaticMarkup(<CourseDetailsForm course={course()} canEdit onSaved={() => {}} />);
    expect(html).not.toContain('aria-label="Linked assessment"');
    perms.add("training.manage_assessments");
    html = renderToStaticMarkup(<CourseDetailsForm course={course()} canEdit onSaved={() => {}} />);
    expect(html).toContain('aria-label="Linked assessment"');               // searchable picker, not a native select
    expect(html).not.toContain("<select");
    expect(html).toContain("— No assessment —");
    expect(html).toContain('aria-label="Reload assessments"');
    expect(html).toContain("does not affect onboarding assessments");
    // The course's current assessment is shown as the picker's value.
    html = renderToStaticMarkup(<CourseDetailsForm course={course({ assessment: { id: "as1", title: "Safety quiz",
      pass_percentage: 70 } })} canEdit onSaved={() => {}} />);
    expect(html).toContain("Safety quiz");
    perms.delete("training.manage_assessments");
  });

  it("assessment picker lists every assessment, explains ineligible ones and searches by name", () => {
    const opts = assessmentPickerOptions([
      { id: "as1", title: "Safety quiz", questions: 5, pass_percentage: 70, eligible: true, reason: "" },
      { id: "as2", title: "Python Practice 2", questions: 0, pass_percentage: 25, eligible: false,
        reason: "No multiple-choice questions yet — add them under Sections in Assessments." },
      { id: "as3", title: "Old quiz", questions: 1, pass_percentage: 60 },          // older server: no eligible flag
    ], null);
    expect(opts.map(o => o.value)).toEqual(["", "as1", "as3", "as2"]);
    expect(opts[1]).toMatchObject({ label: "Safety quiz", sublabel: "5 questions · pass 70%" });
    expect(opts[2].sublabel).toBe("1 question · pass 60%");
    expect(opts[3]).toMatchObject({ disabled: true, group: "Not available yet" });
    expect(opts[3].sublabel).toContain("No multiple-choice questions yet");
    // The course's current assessment stays selectable even if it no longer qualifies.
    const kept = assessmentPickerOptions([{ id: "as2", title: "Python Practice 2", questions: 0, pass_percentage: 25,
                                            eligible: false, reason: "x" }], { id: "as2", title: "Python Practice 2" });
    expect(kept.find(o => o.value === "as2")).toMatchObject({ sublabel: "Currently linked" });
    expect(kept.find(o => o.value === "as2")?.disabled).toBeUndefined();
    // No record limit: 60 assessments → 60 entries (+ "No assessment"); search by name.
    const many = Array.from({ length: 60 }, (_, i) => ({ id: `a${i}`, title: `Assessment ${String(i).padStart(2, "0")}`,
                                                       questions: 10, pass_percentage: 70, eligible: true, reason: "" }));
    many.push({ id: "w", title: "Workplace Do’s and Don’ts – Knowledge Assessment", questions: 10, pass_percentage: 70,
                eligible: true, reason: "" });
    const big = assessmentPickerOptions(many, null);
    expect(big).toHaveLength(62);
    expect(filterSelectOptions(big, "workplace").map(o => o.value)).toEqual(["w"]);
    expect(filterSelectOptions(big, "  ASSESSMENT 5")).toHaveLength(10);         // 50–59, case-insensitive
    expect(filterSelectOptions(big, "")).toHaveLength(62);
    expect(filterSelectOptions(big, "zzz")).toEqual([]);
  });

  it("assessment dropdown opens where it fits and stays inside the viewport at any screen size", () => {
    const field = (top: number, left = 100, width = 400) => ({ top, bottom: top + 40, left, width });
    // Desktop 1366×768, field near the top: opens downwards with the full list height.
    let p = placeSelectPanel(field(200), { width: 1366, height: 768 }, 320, 51);
    expect(p).toMatchObject({ up: false, top: 244, left: 100, width: 400, listMaxHeight: 320 });
    // Same field near the bottom of the screen: no room below → opens upwards, bottom edge just above the field.
    p = placeSelectPanel(field(600), { width: 1366, height: 768 }, 320, 51);
    expect(p.up).toBe(true);
    expect(p.bottom).toBe(768 - 600 + 4);
    expect(p.listMaxHeight).toBe(320);
    // Laptop 1280×600 with the field mid-screen: neither side fits → the bigger side, list shrunk to fit.
    p = placeSelectPanel(field(330), { width: 1280, height: 600 }, 320, 51);
    expect(p.up).toBe(true);
    expect(p.listMaxHeight + 51 + 3).toBeLessThanOrEqual(330 - 4 - 8);
    p = placeSelectPanel(field(200), { width: 1280, height: 600 }, 320, 51);
    expect(p.up).toBe(false);
    expect(p.top! + p.listMaxHeight + 51 + 3).toBeLessThanOrEqual(600 - 8);
    // Mobile 375×667: field wider than the screen / overhanging the right edge → clamped inside.
    p = placeSelectPanel(field(100, 200, 420), { width: 375, height: 667 }, 320, 51);
    expect(p.left).toBeGreaterThanOrEqual(8);
    expect(p.left + p.width).toBeLessThanOrEqual(375 - 8);
    // Without a search row the whole height goes to the list.
    expect(placeSelectPanel(field(200), { width: 1366, height: 768 }, 280, 0).listMaxHeight).toBe(280);
  });
});

describe("employee learning", () => {
  it("lists my courses with progress", () => {
    const mine: MyTraining = { ...row({ status: "in_progress" }), progress_percent: 50, material_count: 2, course: course() };
    fetched["/training/my/"] = [mine];
    const html = renderToStaticMarkup(<MyLearningPage />);
    expect(html).toContain("Safety Basics");
    expect(html).toContain("In Progress");
    expect(html).toContain("50% of required materials");
    fetched["/training/my/"] = [];
    expect(renderToStaticMarkup(<MyLearningPage />)).toContain("No training has been assigned to you yet.");
    fetched["/training/my/"] = [{ ...mine, starts_on: "2026-12-05" }];
    expect(renderToStaticMarkup(<MyLearningPage />)).toContain("Starts 05 Dec 2026");
  });

  it("shows the course thumbnail, or a brand banner with the title when there is none", () => {
    const base: MyTraining = { ...row({ status: "assigned" }), progress_percent: 0, material_count: 1,
                               course: course({ id: "c9", title: "Fire Drill", category: "Safety", has_thumbnail: false }) };
    fetched["/training/my/"] = [base];
    let html = renderToStaticMarkup(<MyLearningPage />);
    expect(html).toContain('data-testid="course-banner"');
    expect(html).not.toContain("<img");
    expect(html.match(/Fire Drill/g)?.length).toBe(2);           // banner + card title
    expect(html).toContain("Safety");
    expect(html).toContain("0% of required materials");           // card details unchanged
    fetched["/training/my/"] = [{ ...base, course: { ...base.course, category: "" } }];
    expect(renderToStaticMarkup(<MyLearningPage />)).toContain("Training");   // no category → generic label
    fetched["/training/my/"] = [{ ...base, course: { ...base.course, has_thumbnail: true } }];
    html = renderToStaticMarkup(<MyLearningPage />);
    expect(html).toContain('data-testid="course-thumbnail"');
    expect(html).toContain("/training/courses/c9/thumbnail/file/");
  });

  it("loads PDFs through the access-checked API and offers a download for PowerPoint", () => {
    const pdf = renderToStaticMarkup(<MaterialViewer assignmentId="a1" material={material()} disabled={false} onProgress={() => {}} />);
    expect(pdf).toContain("Loading document");                           // fetched as a blob, not framed directly
    expect(pdf).not.toContain("<iframe");
    expect(pdf).not.toContain("I have read this");                       // not opened yet
    const opened = material({ progress: { opened_at: new Date().toISOString(), watched_seconds: 0, last_position_seconds: 0,
                                          duration_seconds: null, completed_at: null, completion_method: "" } });
    expect(renderToStaticMarkup(<MaterialViewer assignmentId="a1" material={opened} disabled={false} onProgress={() => {}} />))
      .toContain("I have read this");
    const pptx = renderToStaticMarkup(<MaterialViewer assignmentId="a1" material={material({ file_format: "pptx" })}
                                                      disabled={false} onProgress={() => {}} />);
    expect(pptx).toContain("Download");
    expect(pptx).toContain('href="/api/training/materials/m1/file/"');
  });

  it("embeds external videos with a fallback link", () => {
    const vimeo = renderToStaticMarkup(<MaterialViewer assignmentId="a1" material={material({
      material_type: "external_video", provider: "vimeo", embed_id: "42", external_url: "https://vimeo.com/42" })}
      disabled={false} onProgress={() => {}} />);
    expect(vimeo).toContain("player.vimeo.com/video/42");
    expect(vimeo).toContain("Open the original");
    expect(vimeo).toContain("ask HR");
  });

  it("assessment panel reflects lock, attempts and pass", () => {
    const base = { required: true, title: "Safety quiz", pass_percentage: 60, max_attempts: 2, attempts_used: 0,
                   time_limit_mins: null, best_score_percent: null, last_result: null };
    const render = (s: object) => renderToStaticMarkup(<AssessmentPanel assignmentId="a1" state={{ ...base, ...s }} onDone={() => {}} />);
    expect(render({ unlocked: false, can_attempt: false })).toContain("Complete the required learning materials");
    expect(render({ unlocked: true, can_attempt: true })).toContain("Start assessment");
    expect(render({ unlocked: true, can_attempt: false, attempts_used: 2 })).toContain("No attempts left");
    const done = render({ unlocked: true, can_attempt: false, passed: true, best_score_percent: 80 });
    expect(done).toContain("best score <strong>80%</strong>");
    expect(done).not.toContain("Retake to improve score");
    const retake = render({ unlocked: true, can_attempt: true, can_retake: true, passed: true, best_score_percent: 67,
                            attempts_used: 1, attempts_left: 1 });
    expect(retake).toContain("Retake to improve score");
    expect(retake).toContain("1 retake left");
    expect(retake).toContain("Your best score is kept and the course stays completed");
    expect(render({ unlocked: true, can_attempt: true })).toContain("Pass mark 60% · 0 of 2 attempts used");
    const empty = render({ unlocked: true, can_attempt: false, has_questions: false });
    expect(empty).toContain("This assessment has no questions yet");
    expect(empty).not.toContain("Start assessment");
    expect(empty).not.toContain("No attempts left");
  });
});

describe("assign tab: existing assignments", () => {
  const picker = (employees: PickerPerson[], over: Record<string, unknown> = {}) => {
    fetched["/training/employees/"] = {
      employees, departments: ["Sales"], branches: ["North"], total: employees.length, limit: 300,
      eligible_total: employees.length, already_assigned_total: employees.filter(e => e.assignment).length, ...over,
    };
  };
  const asha: PickerPerson = { ...person, assignment: { id: "a1", status: "in_progress" } };
  const ravi: PickerPerson = { id: "e2", name: "Ravi", employee_id: "E2", branch: "North", department: "Ops", assignment: null };
  const mira: PickerPerson = { id: "e3", name: "Mira", employee_id: "E3", branch: "North", department: "Ops",
                               assignment: { id: "a3", status: "completed" } };

  it("shows assigned employees ticked, locked and with their training status", () => {
    picker([asha, ravi, mira]);
    const html = renderToStaticMarkup(<AssignPanel course={course()} />);
    expect(html).toContain("This course");
    expect(html).toContain('<input type="checkbox" disabled="" aria-label="Asha is already assigned" checked=""/>');
    expect(html).toMatch(/aria-label="Mira is already assigned"/);
    expect(html).toContain("In Progress");
    expect(html).toContain("Completed");
    expect(html).toMatch(/<input type="checkbox" aria-label="Select Ravi"/);
    expect(html).not.toMatch(/aria-label="Select Ravi"[^>]*disabled/);
    expect(html).toContain("Not assigned");
    expect(html).toContain("No new employees selected · 2 already assigned");
  });

  it("labels every status, including overdue and failed", () => {
    picker([{ ...asha, assignment: { id: "a1", status: "overdue" } }, { ...mira, assignment: { id: "a3", status: "failed" } },
            { ...ravi, assignment: { id: "a2", status: "assigned" } }]);
    const html = renderToStaticMarkup(<AssignPanel course={course()} />);
    for (const label of ["Overdue", "Failed Assessment", "Assigned"]) expect(html).toContain(label);
  });

  it("disables assigning and says so when everyone already has the course", () => {
    picker([asha, mira]);
    const html = renderToStaticMarkup(<AssignPanel course={course()} />);
    expect(html).toContain("Every eligible employee already has this course — nothing new to assign.");
    expect(html).toMatch(/<input type="checkbox" aria-label="Select all shown \(not yet assigned\)" disabled=""/);
    expect((html.match(/<button class="btn btn-(outline|filled)"[^>]*disabled=""/g) ?? []).length).toBe(2);
  });

  it("tells HR when the list is cut off at the picker limit", () => {
    picker([ravi], { total: 450, limit: 1 });
    const html = renderToStaticMarkup(<AssignPanel course={course()} />);
    expect(html).toContain("Showing the first 1 of 450 employees");
  });

  it("selection helpers keep new and existing assignments apart", () => {
    expect(selectablePeople([asha, ravi, mira]).map(p => p.id)).toEqual(["e2"]);
    expect(peopleSummary(0, 0)).toBe("No new employees selected");
    expect(peopleSummary(1, 4)).toBe("1 new employee selected · 4 already assigned");
    expect(peopleSummary(3, 0)).toBe("3 new employees selected");
    expect(previewSummary({ eligible: 12, already_assigned: 4, new: 8 })).toBe("12 eligible employees · 4 already assigned · 8 new");
    expect(previewBlockReason({ eligible: 12, already_assigned: 4, new: 8 })).toBe("");
    expect(previewBlockReason({ eligible: 5, already_assigned: 5, new: 0 })).toMatch(/All 5 eligible employees already have/);
    expect(previewBlockReason({ eligible: 1, already_assigned: 1, new: 0 })).toMatch(/This employee already has/);
    expect(previewBlockReason({ eligible: 0, already_assigned: 0, new: 0 })).toBe("No eligible employees match this choice.");
  });
});
