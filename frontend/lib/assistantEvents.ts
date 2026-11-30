// Opens the AIRA assistant (components/VoiceCommandButton.tsx, mounted once in the root layout) from anywhere on the page,
// e.g. the dashboard's "Ask AIRA" button, without passing state through the layout. The assistant enforces the viewer's
// own permissions server-side, so opening it this way grants nothing extra.
export const OPEN_ASSISTANT_EVENT = "aira:open-assistant";

export function openAssistant(): void {
  window.dispatchEvent(new Event(OPEN_ASSISTANT_EVENT));
}
