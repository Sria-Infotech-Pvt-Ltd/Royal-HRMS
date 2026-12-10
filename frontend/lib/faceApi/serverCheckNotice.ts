// One-tap updated notice at a punch (user decision, Dec 2026). Someone registered under the v2 consent notice never
// saw the v3 wording that describes the server face check. While that check is on, their next Punch In / Punch Out
// shows the v3 notice once, BEFORE the camera, and they tap Agree - no new registration. The server tells this browser
// who needs it in the switches it already loaded (`server_check_notice_needed`), so the punch never waits for a request.
//
// Until they agree, this browser does not send the face picture, and the server skips its check for them (it would
// drop a picture anyway). "Not now" continues the punch exactly the same way. With the server check off nothing here
// does anything and no notice is shown.
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { CONSENT_VERSION_SERVER_CHECK } from "./consentNotice";
import { isServerCropEnabled } from "./flowConfig";
import { faceSwitchStore } from "./runtimeSwitches";

// Agreed in this tab, before the switches were read again. Optimistic: the server records the agreement and decides
// on its own whether to use the picture, so a failed request only means the picture is ignored (and the notice comes
// back next time). Cleared once the server confirms (the switches then say the notice is no longer needed).
let isAgreedInThisTab = false;
let unsubscribe: (() => void) | null = null;

export function needsServerCheckNotice(
  serverCrop: boolean = isServerCropEnabled(),
  isNoticeNeeded: boolean = faceSwitchStore.get().serverCheckNoticeNeeded,
): boolean {
  return serverCrop && isNoticeNeeded && !isAgreedInThisTab;
}

/** Send the face picture with this punch capture? Only while the server check is on and the notice is agreed. */
export function shouldSendFaceCrop(): boolean {
  return isServerCropEnabled() && !needsServerCheckNotice();
}

function forgetOnceConfirmed(): void {
  if (unsubscribe) return;
  unsubscribe = faceSwitchStore.subscribe(() => {
    if (faceSwitchStore.get().serverCheckNoticeNeeded) return;
    isAgreedInThisTab = false;
    unsubscribe?.();
    unsubscribe = null;
  });
}

/** The person tapped Agree on the v3 notice. Never waits: the camera opens straight away. */
export function agreeToServerCheckNotice(): void {
  isAgreedInThisTab = true;
  forgetOnceConfirmed();
  clientApi
    .post(API.attendance.faceRegistration.acknowledgeNotice, { consent_text_version: CONSENT_VERSION_SERVER_CHECK })
    .then(() => faceSwitchStore.refresh())
    .catch(() => { isAgreedInThisTab = false; });
}

/** Tests only. */
export function resetServerCheckNotice(): void {
  isAgreedInThisTab = false;
  unsubscribe?.();
  unsubscribe = null;
}
