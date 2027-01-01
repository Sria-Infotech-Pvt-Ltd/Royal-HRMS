// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const put = vi.hoisted(() => vi.fn());
const held = vi.hoisted(() => ({ canEdit: true }));
vi.mock("@/lib/clientApi", () => ({ default: { put } }));
vi.mock("@/hooks/usePermission", () => ({ usePermission: () => held.canEdit }));
vi.mock("@/components/ToastProvider", () => ({ useToast: () => ({ showToast: vi.fn() }) }));

import { API } from "@/lib/api/endpoints";
import NoticeRuleCard, { type NoticeRule } from "./NoticeRuleCard";

const RULE: NoticeRule = { probation_notice_days: 30, confirmed_notice_days: 60, is_ready: true, waiting_message: "" };
const onSaved = vi.fn();
const probation = () => screen.getByLabelText("During probation (days)") as HTMLInputElement;

beforeEach(() => { put.mockReset(); onSaved.mockReset(); held.canEdit = true; });
afterEach(cleanup);

describe("the company's notice period", () => {
  it("saves both numbers", async () => {
    put.mockResolvedValue({ data: {} });
    render(<NoticeRuleCard rule={RULE} onSaved={onSaved} />);
    fireEvent.change(probation(), { target: { value: "15" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(onSaved).toHaveBeenCalledTimes(1));
    expect(put).toHaveBeenCalledWith(API.employees.noticeRule, { probation_notice_days: "15", confirmed_notice_days: "60" });
  });

  it("is read-only without settings.edit, and while the database waits for its update", () => {
    held.canEdit = false;
    render(<NoticeRuleCard rule={RULE} onSaved={onSaved} />);
    expect(probation().readOnly).toBe(true);
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
    cleanup();
    held.canEdit = true;
    render(<NoticeRuleCard rule={{ ...RULE, is_ready: false, waiting_message: "Waiting for the update." }} onSaved={onSaved} />);
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
    expect(screen.getByRole("status").textContent).toContain("Waiting for the update.");
  });
});
