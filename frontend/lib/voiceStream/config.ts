// Live voice streaming switch (TEAM_CONTEXT plan Phase 2D). Set in the app (Settings -> Voice assistant -> Live speech;
// runtimeSwitch.ts), OFF until an admin turns it on. The server checks the same switch before it accepts a socket, so
// when it is off the sockets refuse and every caller falls back to the existing upload / POST /voice/speak/ paths. A
// NEXT_PUBLIC_VOICE_STREAMING value baked into the build still overrides the browser side ("1" = on).
import { API_URL } from "@/lib/config";
import { resolveSwitch } from "@/lib/runtimeSwitchStore";
import { voiceSwitchStore } from "./runtimeSwitch";

export function isVoiceStreamingEnabled(
  raw: string | undefined = process.env.NEXT_PUBLIC_VOICE_STREAMING, runtime: boolean = voiceSwitchStore.get().streaming,
): boolean {
  return resolveSwitch(raw, runtime);
}

/** ws(s)://<api host>/ws/voice/<kind>/ - same derivation as the notifications socket (hooks/useNotifications.ts). */
export function voiceSocketUrl(kind: "stt" | "tts", query = "", apiUrl: string = API_URL): string | null {
  if (!apiUrl) return null;
  const base = apiUrl.replace(/^http/, "ws").replace(/\/+$/, "");
  return `${base}/ws/voice/${kind}/${query ? `?${query}` : ""}`;
}
