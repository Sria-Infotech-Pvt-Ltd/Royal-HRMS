// A change the AI voice assistant proposed (plan Phase 2B, backend assistant_router.payload). Nothing has run yet: it
// runs only after the person says / taps "yes". Present only with VOICE_TOOL_PLANNER on for the person's seat.
export interface VoiceProposal {
  id: string;
  tool: string;
  summary: string;
}

export interface VoiceParseResult {
  intent: string;
  confidence: number;
  result: unknown;
  message: string;
  // TTS confidentiality: the redacted stand-in for `message` that speech
  // synthesis should actually speak — null for almost every intent (speak
  // `message` unchanged, same as before this field existed). Set only for
  // intents whose `message` carries figures or a third party's personal
  // details (payslip amounts, leave balances/dates, another employee's
  // leave type) — see backend apps/voice_commands/executor_result.py's
  // ExecutionResult.speech_message. `message` itself is never redacted —
  // the panel/toast always shows full detail regardless of what's spoken.
  speech_message: string | null;
  // Always present. conversational: true for a multi-turn intent (apply_leave
  // today) on every one of its responses, including an immediate one-shot
  // submission — false for every other intent and for no-match. awaiting_input:
  // true only when this specific response is a clarification question expecting
  // a follow-up answer (pending state now exists server-side); false once a
  // conversational flow has completed, or whenever the intent was never
  // conversational to begin with. See backend apps/voice_commands/conversation.py.
  conversational: boolean;
  awaiting_input: boolean;
  // Whether the recognized intent's own action succeeded — false for a
  // genuinely terminal negative outcome (no-match, a rejected clock_in/out,
  // permission denied, etc.), true for everything else including a normal
  // mid-dialogue continuation (see conversation.py's _payload docstring).
  // Distinct from the HTTP call succeeding, which is a precondition for this
  // field existing at all.
  success: boolean;
  // The detected input language for THIS response — "en" or "hi" — present
  // on every response, not just ones with a Hindi counterpart to select
  // (see backend apps/voice_commands/conversation.py's _payload docstring).
  // Phase 4: drives which language POST /api/voice/speak/ is asked to
  // synthesize this response's spoken text in.
  language: "en" | "hi";
  // True only when this response is a low/mid-confidence "did you mean X?" clarification question (backend
  // conversation_clarification.py) - nothing has executed yet, so a transcript that came from the mic can safely be
  // discarded and retried once through Hindi STT. False for every other turn. Drives recovery only.
  is_clarification: boolean;
  // AI assistant answers only (plan Phase 2): absent on every other response.
  assistant?: boolean;
  proposal?: VoiceProposal | null;
}

export type VoiceCommandStatus = "idle" | "listening" | "processing";
