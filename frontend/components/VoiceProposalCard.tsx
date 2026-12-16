"use client";

// Confirm / Cancel for a change the AI voice assistant proposed (plan Phase 2B). Nothing has changed yet when this
// shows: the buttons send the same "yes" / "no" a spoken answer would, through the normal voice request, and the
// server runs the proposal only on that confirmation (single use, bound to the signed-in person). Only rendered when
// the server sent a proposal, which it does only with VOICE_TOOL_PLANNER on for this person's seat.
import { useT } from "@/hooks/useI18n";
import type { VoiceProposal } from "@/types/voice";

interface VoiceProposalCardProps {
  proposal: VoiceProposal;
  isProcessing: boolean;
  onDecide: (answer: "yes" | "no") => void;
}

export default function VoiceProposalCard({ proposal, isProcessing, onDecide }: VoiceProposalCardProps) {
  const t = useT();
  return (
    <div
      role="group"
      aria-label={proposal.summary}
      data-testid="voice-proposal-card"
      style={{
        display: "flex", flexDirection: "column", gap: 8, padding: "10px 12px", borderRadius: 12,
        background: "var(--bg-low)", border: "1px solid var(--outline-variant, rgba(0,0,0,0.12))",
      }}
    >
      <div style={{ fontSize: 12.5, lineHeight: 1.45, color: "var(--on-bg)" }}>{proposal.summary}</div>
      <div style={{ display: "flex", gap: 8, justifyContent: "flex-end" }}>
        <button type="button" className="btn btn-outline btn-sm" disabled={isProcessing} onClick={() => onDecide("no")}>
          {t("Cancel")}
        </button>
        <button type="button" className="btn btn-filled btn-sm" disabled={isProcessing} onClick={() => onDecide("yes")}>
          {t("Confirm")}
        </button>
      </div>
    </div>
  );
}
