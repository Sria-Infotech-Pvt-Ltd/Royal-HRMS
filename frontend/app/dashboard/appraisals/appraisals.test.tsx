// @vitest-environment jsdom
// Appraisals setup: prerequisite guidance (New Template / New Cycle), load failures vs empty lists,
// deleting rating scales / review templates (confirmation, in-use refusal, deactivate instead),
// permissions, and the global disabled-button style.
import { readFileSync } from "fs";
import path from "path";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

// useFetch: data / error per URL prefix; refetch calls are recorded.
const fetched: Record<string, unknown> = {};
const failed: Record<string, string> = {};
const refetches: string[] = [];
vi.mock("@/hooks/useFetch", () => ({
  useFetch: (url: string | null) => {
    const match = (m: Record<string, unknown>) =>
      url ? Object.keys(m).sort((a, b) => b.length - a.length).find(k => url.startsWith(k)) : undefined;
    const ek = match(failed), dk = match(fetched);
    return { data: !ek && dk ? fetched[dk] : null, loading: false, error: ek ? failed[ek] : null,
             status: ek ? 500 : null, refetch: () => { if (url) refetches.push(url); } };
  },
}));
const perms = new Set<string>();
vi.mock("@/hooks/usePermission", () => ({
  usePermission: (p: string) => perms.has(p),
  useAnyPermission: (...p: string[]) => p.some(x => perms.has(x)),
}));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: () => {} }) }));
vi.mock("@/lib/modulesContext", () => ({ useHasModule: () => true }));
const toasts: [string, string][] = [];
vi.mock("@/components/ToastProvider", () => ({ useToast: () => ({ showToast: (m: string, t: string) => toasts.push([m, t]) }) }));
const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), patch: vi.fn(), delete: vi.fn() }));
vi.mock("@/lib/clientApi", () => ({ default: api }));

import AppraisalsPage from "./page";
import type { Scale, Template } from "@/lib/performance";

const SCALES = "/appraisals/scales/", TEMPLATES = "/appraisals/templates/", CYCLES = "/appraisals/cycles/";
const scale = (over: Partial<Scale> = {}): Scale => ({
  id: "s1", name: "5 point", min_value: "1", max_value: "5", is_active: true,
  bands: [{ label: "Meets", min: "1", max: "5" }], ...over,
});
const template = (over: Partial<Template> = {}): Template => ({
  id: "t1", name: "Annual review", description: "", rating_scale: "s1", rating_scale_name: "5 point",
  is_active: true, section_count: 2, ...over,
});

let el: HTMLDivElement, root: Root;
function mount(tab: "Review Templates" | "Appraisal Cycles") {
  el = document.createElement("div");
  document.body.appendChild(el);
  root = createRoot(el);
  act(() => root.render(<AppraisalsPage />));
  click(button(tab));
}
const buttons = () => Array.from(el.querySelectorAll("button")) as HTMLButtonElement[];
const button = (text: string) => {
  const b = buttons().find(x => x.textContent?.trim().includes(text));
  if (!b) throw new Error(`No button "${text}" in: ${buttons().map(x => x.textContent?.trim()).join(" | ")}`);
  return b;
};
const hasButton = (text: string) => buttons().some(x => x.textContent?.trim().includes(text));
function click(b: Element) { act(() => { (b as HTMLButtonElement).click(); }); }
async function clickAsync(b: Element) { await act(async () => { (b as HTMLButtonElement).click(); }); }

beforeEach(() => {
  for (const m of [fetched, failed]) for (const k of Object.keys(m)) delete m[k];
  refetches.length = 0;
  toasts.length = 0;
  perms.clear();
  perms.add("performance.manage_templates").add("performance.manage_cycles");
  fetched[CYCLES] = [];
  for (const f of Object.values(api)) f.mockReset();
  api.get.mockResolvedValue({ data: { data: { results: [] } } });
});
afterEach(() => { act(() => root.unmount()); el.remove(); });

describe("New Template prerequisites", () => {
  it("is clickable with no rating scale, explains why, and chains scale → template with the scale preselected", async () => {
    fetched[SCALES] = []; fetched[TEMPLATES] = [];
    mount("Review Templates");
    const newTpl = button("New Template");
    expect(newTpl.disabled).toBe(false);
    click(newTpl);
    expect(el.textContent).toContain("Create a rating scale first");
    click(button("Create Rating Scale"));
    expect(el.textContent).toContain("New Rating Scale");
    api.post.mockResolvedValueOnce({ data: { data: scale({ id: "s9", name: "Fresh scale" }) } });
    await clickAsync(button("Save"));
    expect(api.post).toHaveBeenCalledWith(SCALES, expect.objectContaining({ name: "" }));
    expect(refetches).toContain(SCALES);                       // scale list refreshed straight away
    expect(el.textContent).toContain("New Review Template");
    const select = el.querySelector("#tp-scale") as HTMLSelectElement;
    expect(select.value).toBe("s9");
    expect(select.textContent).toContain("Fresh scale");
  });

  it("opens the template form directly when an active scale exists", () => {
    fetched[SCALES] = [scale()]; fetched[TEMPLATES] = [];
    mount("Review Templates");
    click(button("New Template"));
    expect(el.textContent).toContain("New Review Template");
    expect(el.querySelector("[data-testid=setup-guide]")).toBeNull();
  });

  it("explains that the existing scales are inactive", () => {
    fetched[SCALES] = [scale({ is_active: false })]; fetched[TEMPLATES] = [];
    mount("Review Templates");
    click(button("New Template"));
    expect(el.textContent).toContain("the existing ones are inactive");
    expect(hasButton("Create Rating Scale")).toBe(true);
  });

  it("does not create a template from an inactive new scale", async () => {
    fetched[SCALES] = []; fetched[TEMPLATES] = [];
    mount("Review Templates");
    click(button("New Template"));
    click(button("Create Rating Scale"));
    api.post.mockResolvedValueOnce({ data: { data: scale({ id: "s9", is_active: false }) } });
    await clickAsync(button("Save"));
    expect(el.textContent).not.toContain("New Review Template");
    expect(el.textContent).toContain("Create a rating scale first");
  });
});

describe("load failures are not shown as empty lists", () => {
  it("shows the error with Retry instead of 'No rating scales yet', and New Template explains it", () => {
    failed[SCALES] = "Server error"; fetched[TEMPLATES] = [];
    mount("Review Templates");
    expect(el.textContent).toContain("Couldn't load rating scales: Server error");
    expect(el.textContent).not.toContain("No rating scales yet.");
    expect(el.textContent).toContain("No templates yet.");
    click(button("New Template"));
    expect(el.textContent).toContain("Rating scales unavailable");
    click(buttons().filter(b => b.textContent?.trim() === "Retry").pop()!);
    expect(refetches).toContain(SCALES);
  });

  it("shows a template load failure separately", () => {
    fetched[SCALES] = [scale()]; failed[TEMPLATES] = "Timed out";
    mount("Review Templates");
    expect(el.textContent).toContain("Couldn't load review templates: Timed out");
    expect(el.textContent).not.toContain("No templates yet.");
  });
});

describe("deleting rating scales and review templates", () => {
  it("asks for confirmation, deletes an unused template and refreshes the lists", async () => {
    fetched[SCALES] = [scale()]; fetched[TEMPLATES] = [template()];
    api.delete.mockResolvedValueOnce({ data: { message: "Template deleted." } });
    mount("Review Templates");
    click(el.querySelector('[aria-label="Delete Annual review"]')!);
    expect(el.textContent).toContain("Delete Annual review?");
    expect(api.delete).not.toHaveBeenCalled();                 // nothing happens before confirming
    await clickAsync(el.querySelector(".modal-footer .btn-danger")!);
    expect(api.delete).toHaveBeenCalledWith("/appraisals/templates/t1/");
    expect(toasts).toContainEqual(["Template deleted.", "success"]);
    expect(refetches).toEqual(expect.arrayContaining([TEMPLATES, SCALES]));
  });

  it("cancelling the confirmation deletes nothing", () => {
    fetched[SCALES] = [scale()]; fetched[TEMPLATES] = [];
    mount("Review Templates");
    click(el.querySelector('[aria-label="Delete 5 point"]')!);
    click(el.querySelector(".modal-footer .btn-ghost")!);
    expect(api.delete).not.toHaveBeenCalled();
  });

  it("explains an in-use refusal and offers Deactivate instead", async () => {
    fetched[SCALES] = [scale()]; fetched[TEMPLATES] = [template()];
    const reason = '"5 point" is used by 1 review template(s), so it can\'t be deleted. Deactivate it instead.';
    api.delete.mockRejectedValueOnce({ status: 409, message: reason, response: { data: { message: reason } } });
    api.patch.mockResolvedValueOnce({ data: { data: scale({ is_active: false }) } });
    mount("Review Templates");
    click(el.querySelector('[aria-label="Delete 5 point"]')!);
    await clickAsync(el.querySelector(".modal-footer .btn-danger")!);
    expect(el.textContent).toContain("Can't delete this rating scale");
    expect(el.textContent).toContain("is used by 1 review template(s)");
    await clickAsync(button("Deactivate instead"));
    expect(api.patch).toHaveBeenCalledWith("/appraisals/scales/s1/", { is_active: false });
    expect(refetches).toContain(SCALES);
    expect(el.textContent).not.toContain("Can't delete this rating scale");
  });

  it("offers no deactivation for an already inactive record", async () => {
    fetched[SCALES] = [scale()]; fetched[TEMPLATES] = [template({ is_active: false })];
    api.delete.mockRejectedValueOnce({ status: 409, response: { data: { message: "Used by 1 appraisal cycle(s)." } } });
    mount("Review Templates");
    click(el.querySelector('[aria-label="Delete Annual review"]')!);
    await clickAsync(el.querySelector(".modal-footer .btn-danger")!);
    expect(el.textContent).toContain("It is already inactive.");
    expect(hasButton("Deactivate instead")).toBe(false);
  });

  it("reports other delete failures as an error toast", async () => {
    fetched[SCALES] = [scale()]; fetched[TEMPLATES] = [];
    api.delete.mockRejectedValueOnce({ status: 403, response: { data: { message: "Permission denied." } } });
    mount("Review Templates");
    click(el.querySelector('[aria-label="Delete 5 point"]')!);
    await clickAsync(el.querySelector(".modal-footer .btn-danger")!);
    expect(toasts).toContainEqual(["Permission denied.", "error"]);
  });
});

describe("permissions", () => {
  it("hides New Template, New Scale, Edit and Delete without template management", () => {
    perms.clear(); perms.add("performance.view");
    fetched[SCALES] = [scale()]; fetched[TEMPLATES] = [template()];
    mount("Review Templates");
    for (const t of ["New Template", "New Scale", "Edit", "Delete"]) expect(hasButton(t)).toBe(false);
    expect(el.textContent).toContain("Annual review");
  });

  it("settings.edit (System Admin) can manage", () => {
    perms.clear(); perms.add("settings.edit");
    fetched[SCALES] = [scale()]; fetched[TEMPLATES] = [template()];
    mount("Review Templates");
    expect(hasButton("New Template") && hasButton("New Scale") && hasButton("Delete")).toBe(true);
  });
});

describe("New Cycle prerequisites", () => {
  it("still allows a draft without a template", () => {
    fetched[TEMPLATES] = []; fetched[SCALES] = [scale()];
    mount("Appraisal Cycles");
    click(button("New Cycle"));
    expect(el.textContent).toContain("No active review template");
    click(button("Save a draft without a template"));
    expect(el.textContent).toContain("New Appraisal Cycle");
    expect((el.querySelector("#cy-tpl") as HTMLSelectElement).value).toBe("");
  });

  it("creates the template first and preselects it in the new cycle", async () => {
    fetched[TEMPLATES] = []; fetched[SCALES] = [scale()];
    mount("Appraisal Cycles");
    click(button("New Cycle"));
    click(button("Create Review Template"));
    expect(el.textContent).toContain("New Review Template");
    api.post.mockResolvedValueOnce({ data: { data: template({ id: "t7", name: "Fresh template" }) } });
    await clickAsync(button("Save"));
    expect(api.post).toHaveBeenCalledWith(TEMPLATES, expect.anything());
    expect(refetches).toContain(TEMPLATES);
    expect(el.textContent).toContain("New Appraisal Cycle");
    expect((el.querySelector("#cy-tpl") as HTMLSelectElement).value).toBe("t7");
  });

  it("chains rating scale → template → cycle when nothing exists yet", async () => {
    fetched[TEMPLATES] = []; fetched[SCALES] = [];
    mount("Appraisal Cycles");
    click(button("New Cycle"));
    click(button("Create Review Template"));
    expect(el.textContent).toContain("Create a rating scale first");
    click(button("Create Rating Scale"));
    api.post.mockResolvedValueOnce({ data: { data: scale({ id: "s9" }) } });
    await clickAsync(button("Save"));
    expect((el.querySelector("#tp-scale") as HTMLSelectElement).value).toBe("s9");
  });

  it("without template permission it explains whom to ask and offers only the draft", () => {
    perms.clear(); perms.add("performance.manage_cycles");
    fetched[TEMPLATES] = [];
    mount("Appraisal Cycles");
    click(button("New Cycle"));
    expect(el.textContent).toContain("Ask someone who manages review templates");
    expect(hasButton("Create Review Template")).toBe(false);
    expect(hasButton("Save a draft without a template")).toBe(true);
  });

  it("explains a template load failure and still allows a draft", () => {
    failed[TEMPLATES] = "Server error";
    mount("Appraisal Cycles");
    click(button("New Cycle"));
    expect(el.textContent).toContain("Review templates unavailable");
    click(button("Save a draft anyway"));
    expect(el.textContent).toContain("New Appraisal Cycle");
  });

  it("opens the cycle form directly when an active template exists", () => {
    fetched[TEMPLATES] = [template()];
    mount("Appraisal Cycles");
    click(button("New Cycle"));
    expect(el.textContent).toContain("New Appraisal Cycle");
  });

  it("shows a cycle list failure instead of 'No appraisal cycles yet'", () => {
    delete fetched[CYCLES]; failed[CYCLES] = "Server error"; fetched[TEMPLATES] = [];
    mount("Appraisal Cycles");
    expect(el.textContent).toContain("Couldn't load appraisal cycles: Server error");
  });
});

describe("disabled buttons", () => {
  it("the global stylesheet dims disabled buttons, shows a not-allowed cursor and drops the hover change", () => {
    const css = readFileSync(path.resolve(__dirname, "../../globals.css"), "utf8");
    const rule = css.match(/\.btn:disabled\s*\{([^}]*)\}/)?.[1] ?? "";
    expect(rule).toContain("opacity: 0.5");
    expect(rule).toContain("cursor: not-allowed");
    for (const v of ["filled", "outline", "ghost", "danger", "success"]) expect(css).toContain(`.btn-${v}:disabled:hover`);
  });

  it("a disabled button ignores clicks", () => {
    const onClick = vi.fn();
    el = document.createElement("div");
    root = createRoot(el);
    act(() => root.render(<button className="btn btn-filled" disabled onClick={onClick}>Go</button>));
    click(el.querySelector("button")!);
    expect(onClick).not.toHaveBeenCalled();
  });
});
