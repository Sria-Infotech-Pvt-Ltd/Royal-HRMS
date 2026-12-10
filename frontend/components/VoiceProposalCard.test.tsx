// @vitest-environment jsdom
// Plan Phase 2B: the AI assistant's Confirm / Cancel card, and that the panel shows it only for a real proposal.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import VoiceProposalCard from "./VoiceProposalCard";
import VoiceConversationPanel from "./VoiceConversationPanel";
import type { VoiceProposal } from "@/types/voice";

const PROPOSAL: VoiceProposal = { id: "p-1", tool: "cancel_leave", summary: "Cancel your pending leave request?" };

afterEach(() => cleanup());

describe("VoiceProposalCard", () => {
  it("shows the server's own summary with Confirm and Cancel", () => {
    render(<VoiceProposalCard proposal={PROPOSAL} isProcessing={false} onDecide={vi.fn()} />);
    expect(screen.getByTestId("voice-proposal-card").textContent).toContain("Cancel your pending leave request?");
    expect(screen.getByRole("group").getAttribute("aria-label")).toBe(PROPOSAL.summary);
  });

  it("Confirm sends yes and Cancel sends no - the same answers as speaking", () => {
    const onDecide = vi.fn();
    render(<VoiceProposalCard proposal={PROPOSAL} isProcessing={false} onDecide={onDecide} />);
    fireEvent.click(screen.getByText("Confirm"));
    fireEvent.click(screen.getByText("Cancel"));
    expect(onDecide.mock.calls).toEqual([["yes"], ["no"]]);
  });

  it("disables both buttons while a request is in flight (no double confirm)", () => {
    render(<VoiceProposalCard proposal={PROPOSAL} isProcessing onDecide={vi.fn()} />);
    for (const label of ["Confirm", "Cancel"]) {
      expect((screen.getByText(label) as HTMLButtonElement).disabled).toBe(true);
    }
  });
});

function renderPanel(proposal?: VoiceProposal | null) {
  const onSubmitText = vi.fn();
  render(
    <VoiceConversationPanel
      transcript="cancel my leave" message="Cancel your pending leave request?" phase="result"
      isListening={false} isProcessing={false} interimTranscript=""
      onStartListening={vi.fn()} onStopListening={vi.fn()} onSubmitText={onSubmitText} onClose={vi.fn()}
      isMuted={false} onToggleMute={vi.fn()} isListeningForInterruption={false} history={[]} proposal={proposal}
    />,
  );
  return onSubmitText;
}

describe("VoiceConversationPanel with a proposal", () => {
  it("shows no card without a proposal (the panel exactly as before)", () => {
    renderPanel();
    expect(screen.queryByTestId("voice-proposal-card")).toBeNull();
    cleanup();
    renderPanel(null);
    expect(screen.queryByTestId("voice-proposal-card")).toBeNull();
  });

  it("Confirm goes through the normal voice request as a yes", () => {
    const onSubmitText = renderPanel(PROPOSAL);
    fireEvent.click(screen.getByText("Confirm"));
    expect(onSubmitText).toHaveBeenCalledWith("yes");
  });
});
