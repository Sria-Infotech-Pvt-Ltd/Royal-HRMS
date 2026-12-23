// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { PersonAvatar } from "./ApprovalTabChrome";

describe("PersonAvatar", () => {
  afterEach(cleanup);

  it("shows the photo when there is one", () => {
    render(<PersonAvatar name="Asha Verma" photoUrl="http://x/a.png" />);
    expect(screen.getByRole("img").getAttribute("src")).toBe("http://x/a.png");
  });

  it("shows initials when there is no photo", () => {
    render(<PersonAvatar name="Asha Verma" photoUrl={null} />);
    expect(screen.queryByRole("img")).toBeNull();
    expect(screen.getByText("AV")).toBeTruthy();
  });

  it("falls back to initials when the photo fails to load", () => {
    render(<PersonAvatar name="Asha Verma" photoUrl="http://x/broken.png" />);
    fireEvent.error(screen.getByRole("img"));
    expect(screen.getByText("AV")).toBeTruthy();
  });
});
