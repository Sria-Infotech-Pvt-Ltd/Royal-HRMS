# Location consent wording, version v1 (DRAFT, not approved)

Status: draft prepared for legal and HR review. It is not legal advice and has not been approved. Items in [brackets] must be filled in by the company. The app shows this text; the server stores only the version label (`consent_text_version`, now `v1`). Change the label whenever the approved text changes, so everyone is asked again.

## Screen text (employee)

**Automatic attendance and your location**

[Company Name] would like to record your attendance automatically when you arrive at and leave your office. To do this, the app uses your phone's location.

**What we collect**
- Your phone's location (latitude, longitude and accuracy) when it is near your assigned office, during [attendance hours], while this feature is on for you.
- The time you arrive and leave, and the result of your daily face check.
- Basic details of your phone (model and app version) so we can confirm it is your enrolled phone.

**What we do not do**
- We do not track you outside [attendance hours] or away from your assigned office area.
- We do not show your location to your colleagues.

**Why**
To mark your attendance and calculate your working time for payroll, and to correct mistakes.

**Who can see it**
[HR attendance team and your reporting manager, as set by the company], only as needed for attendance.

**How long we keep it**
Exact location coordinates are erased after [180] days. Your attendance record and daily summary are kept as part of your employment records for as long as the law and company policy require. Records of rejected location events are deleted after [90] days.

**Your choice**
You can withdraw consent at any time in the app. After you withdraw, your location is no longer collected and you can mark attendance in the way your company allows. [Contact for questions: HR email or phone.]

[Accept]   [Not now]

## Approved settings (owner, 2026-12-15)

| Rule | Value |
|---|---|
| `consent_required` | on |
| `consent_text_version` | `v1` |
| `location_retention_days` | 180 |
| `rejected_retention_days` | 90 |

These are administrator settings (`PUT admin/rules/`); the code defaults are unchanged (consent off, retention 0 = keep). They are not switched on in any database yet. Switch them on only after the wording is approved, because the nightly job then starts erasing old coordinates.

## Open points for legal and HR
- Confirm the lawful basis and notice wording under the Digital Personal Data Protection Act for employee location data.
- Fill the bracketed items; check the local-language versions.
- Confirm how long the attendance record itself must be kept.
- Confirm what a withdrawn employee uses instead (manual punch today).
