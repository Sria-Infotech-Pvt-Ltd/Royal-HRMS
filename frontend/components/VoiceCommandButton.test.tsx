// @vitest-environment jsdom
// The assistant sits in the root layout and survives a client-side sign-out / sign-in, so its chat state must be
// dropped whenever the signed-in person changes - otherwise the next person on the tab sees the previous one's chat.
import { useEffect } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render } from "@testing-library/react";
import type { UserInfo } from "@/lib/auth";

const state = vi.hoisted(() => ({ user: null as UserInfo | null, mounts: 0, unmounts: 0 }));

vi.mock("next/navigation", () => ({ usePathname: () => "/dashboard" }));
vi.mock("@/hooks/useCurrentUser", () => ({ useCurrentUser: () => state.user }));
vi.mock("@/hooks/useI18n", () => ({ useT: () => (text: string) => text }));
vi.mock("@/hooks/useVoiceMutePreference", () => ({ useVoiceMutePreference: () => ({ isMuted: false, toggleMuted: vi.fn() }) }));
vi.mock("@/lib/voiceStream/runtimeSwitch", () => ({ voiceSwitchStore: { load: vi.fn() } }));
vi.mock("@/components/VoiceConversationPanel", () => ({ default: () => null }));
vi.mock("@/components/FaceVerificationModal", () => ({ default: () => null }));
// Stands in for the real hook: counts how often the assistant's state is created and torn down.
vi.mock("@/hooks/useVoiceCommand", () => ({
  useVoiceCommand: () => {
    useEffect(() => {
      state.mounts += 1;
      return () => { state.unmounts += 1; };
    }, []);
    return {
      status: "idle", interimTranscript: "", isDisabled: false, startListening: vi.fn(), stopListening: vi.fn(),
      submitTranscript: vi.fn(), submitFaceProof: vi.fn(), conversation: null, closeConversation: vi.fn(),
      isListeningForInterruption: false, history: [], lockoutSecondsRemaining: 0,
    };
  },
}));

import VoiceCommandButton from "./VoiceCommandButton";

function userWithId(userId: string): UserInfo {
  // Only userId matters to the component under test; the rest of UserInfo is irrelevant here.
  return { userId } as UserInfo;
}

beforeEach(() => {
  state.user = null;
  state.mounts = 0;
  state.unmounts = 0;
});

afterEach(() => cleanup());

describe("VoiceCommandButton chat isolation between users", () => {
  it("starts a fresh assistant when a different person signs in on the same tab", () => {
    state.user = userWithId("admin-1");
    const { rerender } = render(<VoiceCommandButton />);
    expect(state.mounts).toBe(1);

    state.user = userWithId("employee-2");
    rerender(<VoiceCommandButton />);

    expect(state.unmounts).toBe(1);
    expect(state.mounts).toBe(2);
  });

  it("drops the assistant's state on sign-out", () => {
    state.user = userWithId("admin-1");
    const { rerender } = render(<VoiceCommandButton />);

    state.user = null;
    rerender(<VoiceCommandButton />);

    expect(state.unmounts).toBe(1);
  });

  it("keeps the same assistant (and its chat) while the same person moves around the app", () => {
    state.user = userWithId("admin-1");
    const { rerender } = render(<VoiceCommandButton />);

    state.user = { ...userWithId("admin-1") };
    rerender(<VoiceCommandButton />);

    expect(state.mounts).toBe(1);
    expect(state.unmounts).toBe(0);
  });
});
