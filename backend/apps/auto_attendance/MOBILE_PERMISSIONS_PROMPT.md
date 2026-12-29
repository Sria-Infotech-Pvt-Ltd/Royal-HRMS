# Smart Geo on the phone: permissions, settings and the setup checklist

For the mobile (Flutter/Android) team. Read with `MOBILE_API_CONTRACT.md` and `MOBILE_TEAM_PROMPT.md`.

## The prompt

You build the Smart Geo permission and setup experience of the AIRA HRMS Android app. Smart Geo only works when **every required item below is on**. Today a person can silently lose arrivals and departures because one of them is off. Build a guided setup that finds each missing item, explains it in plain words, takes the person to the right Android screen, and re-checks when they come back. Never ask for a permission the person has already given. Never collect or send location outside the signed event upload.

### 1. Android permissions and settings (check all, in this order)

| # | Item | Required | Why | How to fix |
|---|---|---|---|---|
| 1 | Precise location (`ACCESS_FINE_LOCATION`) | Yes | The office fence is a few hundred metres wide. Approximate location (coarse) is not enough. | Request it. If the person chose "Approximate", ask again and explain; deep link to app settings. |
| 2 | Background location, "Allow all the time" (`ACCESS_BACKGROUND_LOCATION`) | Yes | Arrival and departure must be detected with the app closed. "Only while using the app" misses most events. | On Android 10+ this is a separate step after item 1, and on Android 11+ it can only be set from the app's location settings screen. Show a screen that explains this first, then deep link there. |
| 3 | Location services switched on | Yes | The geofence cannot fire with the phone's location off. | `Settings.ACTION_LOCATION_SOURCE_SETTINGS`. Also detect it being switched off later and warn. |
| 4 | Notifications (`POST_NOTIFICATIONS`, Android 13+) and the channel `face_verification` not muted | Yes | Daily face-check reminders and server notices (arrival, departure, payslip) need them. | Request, then check the channel importance. Deep link to the channel settings. |
| 5 | Battery: "Unrestricted" / not optimised (`REQUEST_IGNORE_BATTERY_OPTIMIZATIONS` flow, plus the maker's own "autostart / protected apps" screen on Xiaomi, Oppo, Vivo, Realme, Huawei, Samsung, OnePlus) | Yes | The system kills background work and drops geofences on many phones. This is the main reason an exit is never recorded. | Detect, explain, deep link. Re-check on every app start, because updates reset it. |
| 6 | Google Play services present and up to date | Yes | Geofencing and Firebase push use it. | Show Google's own resolution dialog when missing or old. |
| 7 | Physical activity recognition (`ACTIVITY_RECOGNITION`), if you use it to improve arrival detection | Only if used | Optional accuracy aid. | Ask only if the feature uses it. |
| 8 | Automatic date, time and time zone | Yes | Event times come from the phone clock. A wrong clock makes events look old or future and they are rejected. | Detect a large difference against `serverTime` from `today/`; send the person to Date & time settings. |
| 9 | Mock locations off | Yes | Faked locations are flagged for review. | Detect developer-option mock apps; tell the person to turn it off. |
| 10 | Internet (mobile data or wifi), data saver not blocking the app | Yes | Events upload when the phone is online; the app must be allowed to use data in the background. | Detect "restricted background data" and deep link. |
| 11 | App is not force-stopped, not "paused if unused" | Yes | Android 11+ removes permissions from apps not opened for months, and "pause app activity" stops background work. | Turn "Pause app activity if unused" off; deep link to app info. |
| 12 | Screen-lock set on the phone | Recommended | The daily face check and device key are safer with a lock. | Detect and advise. |
| 13 | Camera (`CAMERA`) | Yes, for the daily face check | The face check needs it. | Request it when the person first opens the face check, with a clear reason. |

### 2. One screen: "Smart Geo setup"

- Show a checklist. Each row has a plain title, a one-line reason, a green tick or a clear action button, and for items that need an Android screen a "Open settings" button.
- A single status at the top: "Ready", or "N things to fix". Never show a green "Ready" while any required item is missing.
- Run the check on app start, on resume, after returning from a settings screen, and every 6 hours in the background. Raise a local notice (once a day, not repeatedly) when something that was on has turned off: "Smart Geo cannot see when you arrive. Open the app to fix: Location is set to 'While using the app'".
- Merge with the server checklist (below). Show both lists together, grouped "On your phone" and "Set by the company".
- No scary wording, no blame. Plain English, short. All texts go through the app's translation system.

### 3. The server checklist (already built)

`GET /api/attendance/auto/today/` now returns `setup`:

```
"setup": {
  "isReady": false,
  "missingRequired": ["DEVICE_ACTIVE"],
  "checks": [ { "code": "...", "ok": true|false, "required": true|false, "hint": "..." } ]
}
```

Codes: `CONSENT_GIVEN`, `DEVICE_REGISTERED`, `DEVICE_ACTIVE`, `BRANCH_FENCE_READY`, `PUSH_ADDRESS_REGISTERED`, `PUSH_AVAILABLE_ON_SERVER`, `DAILY_FACE_CHECK_DONE`. Only the first four are required. The `hint` text is English; map each `code` to your own translated text and use `hint` only as a fallback. Unknown codes may appear later: show them generically. `setup` is absent when `feature` is `FEATURE_DISABLED` or `NOT_ENABLED`.

How the app should act on it:
- `DEVICE_REGISTERED` false: show "Ask HR for an enrolment code" and the enrolment screen.
- `DEVICE_ACTIVE` false while registered: the phone was signed out or its password changed. Re-authorize by signing in again, never ask HR for this. If re-authorization is refused, the phone was removed: "Ask HR for a new code".
- `CONSENT_GIVEN` false: show the consent notice.
- `BRANCH_FENCE_READY` false: "Your office location is not set yet. Tell HR." Nothing the phone can do.
- `PUSH_ADDRESS_REGISTERED` false: make sure the push token is registered (`POST push/token/`) after notifications are allowed. Do not loop on `DELETE push/token/`.
- `DAILY_FACE_CHECK_DONE` false: show "Do today's face check" with a button.

### 4. What to report back to the server

Nothing new. Do not send permission state, location or device details anywhere except the existing signed event upload. (If support later needs the phone's health, we will add one reviewed endpoint.)

### 5. Rules

- Ask for permissions one at a time, only when needed, with a reason the person can read in under 10 seconds.
- Handle "Don't ask again": detect it and go straight to the settings screen.
- Test on: stock Android 12, 13, 14, 15; Samsung One UI; Xiaomi/HyperOS; Oppo/Realme; Vivo; OnePlus. For each, record the steps to switch the battery item to unrestricted and put them in the in-app help.
- Test the loss cases: location turned off after setup; battery set back to optimised; background location downgraded; app force-stopped; notification channel muted; clock changed by hand. Each must show a clear warning within one app start.
- Never show or log latitude, longitude, device keys, tokens or the enrolment code in the checklist or its logs.

## Acceptance

1. A new install walks the person through every required item with no dead ends.
2. A person who disables any required item sees the warning on the next app start and an in-the-moment local notice within 6 hours.
3. The checklist shows the server items from `today/.setup` and they update after the person fixes them.
4. All wording is translated; no hard-coded English except as fallback.
5. The app never claims Smart Geo is working when an item is missing.
