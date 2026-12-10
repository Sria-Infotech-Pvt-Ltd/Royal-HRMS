// One entry point for "something the voice panel can play" (plan Phase 2D). With live speech on (the in-app switch,
// runtimeSwitch.ts) it tries the live
// WebSocket first; otherwise - and whenever streaming gives nothing - it is exactly the existing POST /voice/speak/
// blob, so with the switch off the voice panel plays audio the same way as before.
import { fetchSpeechAudio, type TtsLanguage } from "@/lib/voiceTts";
import { isVoiceStreamingEnabled } from "./config";
import { voiceSwitchStore } from "./runtimeSwitch";
import { openStreamingSpeech, type SpeechSource } from "./ttsStream";

export type { SpeechSource };

export async function openSpeechSource(text: string, language: TtsLanguage): Promise<SpeechSource | null> {
  voiceSwitchStore.refresh(); // never waits: the value loaded when the voice button mounted (off until known)
  if (isVoiceStreamingEnabled()) {
    const streamed = await openStreamingSpeech(text, language);
    if (streamed) return streamed;
  }
  const blob = await fetchSpeechAudio(text, language);
  if (!blob) return null;
  const url = URL.createObjectURL(blob);
  return { url, release: () => URL.revokeObjectURL(url) };
}
