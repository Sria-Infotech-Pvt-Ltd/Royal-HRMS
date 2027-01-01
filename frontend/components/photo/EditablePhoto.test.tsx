// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import EditablePhoto from "./EditablePhoto";
import ViewablePhoto from "./ViewablePhoto";

vi.mock("@/components/PhotoCropDialog", () => ({
  default: ({ file, onCropped }: { file: File; onCropped: (cropped: File) => void }) => <button type="button" onClick={() => onCropped(file)}>Use photo</button>,
}));
afterEach(cleanup);

const URL_OF_PHOTO = "https://files.example.com/asha.jpg";
const picture = <span>AR</span>;

describe("ViewablePhoto", () => {
  it("opens the full photo without a click reaching what is behind it, and closes with X, Esc or beside the photo", () => {
    const behind = vi.fn();
    render(<div onClick={behind}><ViewablePhoto name="Asha Rao" photoUrl={URL_OF_PHOTO}>{picture}</ViewablePhoto></div>);
    const open = () => fireEvent.click(screen.getByRole("button", { name: "View photo of Asha Rao" }));
    open();
    expect((screen.getByRole("img", { name: "Photo of Asha Rao" }) as HTMLImageElement).src).toBe(URL_OF_PHOTO);
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    open();
    fireEvent.keyDown(document.activeElement ?? document.body, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
    open();
    fireEvent.click(screen.getByRole("img").parentElement as HTMLElement);
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(behind).not.toHaveBeenCalled();
  });

  it("leaves the initials as they are when there is no photo, and says when a photo does not load", () => {
    const { rerender } = render(<ViewablePhoto name="Asha Rao" photoUrl={null}>{picture}</ViewablePhoto>);
    expect(screen.queryByRole("button")).toBeNull();
    rerender(<ViewablePhoto name="Asha Rao" photoUrl={URL_OF_PHOTO}>{picture}</ViewablePhoto>);
    fireEvent.click(screen.getByRole("button", { name: "View photo of Asha Rao" }));
    fireEvent.error(screen.getByRole("img"));
    expect(screen.getByText("The photo could not be loaded.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Change photo" })).toBeNull();
  });
});

describe("EditablePhoto", () => {
  const show = (photoUrl: string | null, isUploading = false) => {
    const onUpload = vi.fn();
    const { container } = render(<EditablePhoto name="Asha Rao" photoUrl={photoUrl} isUploading={isUploading} onUpload={onUpload}>{picture}</EditablePhoto>);
    return { onUpload, input: container.querySelector("input[type=file]") as HTMLInputElement };
  };

  it("crops a chosen file before it is uploaded", () => {
    const { onUpload, input } = show(null);
    const file = new File(["x"], "asha.png", { type: "image/png" });
    expect(screen.getByRole("button", { name: "Add a photo of Asha Rao" })).toBeTruthy();
    fireEvent.change(input, { target: { files: [file] } });
    expect(onUpload).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Use photo" }));
    expect(onUpload).toHaveBeenCalledWith(file);
  });

  it("offers to change a photo from the full view, which closes first", () => {
    const { input } = show(URL_OF_PHOTO);
    const ask = vi.spyOn(input, "click");
    fireEvent.click(screen.getByRole("button", { name: "View photo of Asha Rao" }));
    fireEvent.click(screen.getByRole("button", { name: "Change photo" }));
    expect(ask).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("does not offer another change while one is being uploaded", () => {
    show(URL_OF_PHOTO, true);
    fireEvent.click(screen.getByRole("button", { name: "View photo of Asha Rao" }));
    expect(screen.queryByRole("button", { name: "Change photo" })).toBeNull();
  });
});
