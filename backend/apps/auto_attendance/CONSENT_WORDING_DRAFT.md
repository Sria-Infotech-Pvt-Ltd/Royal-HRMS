# Location consent wording, version v2 (PROPOSED, NOT APPROVED)

Status: proposed wording for version v2, prepared 2026-12-21. It is NOT approved and NOT active: the demo (Neon) database still holds `consent_text_version` = `v1`, and nothing is asked again until the owner approves this text and the version is changed to `v2`. This is not legal advice; the legal review under the Digital Personal Data Protection Act (open points at the end) is still to be done. The app shows this text; the server stores only the version label (`consent_text_version`). Change the label whenever the approved text changes, so everyone is asked again. Historical consent records (including the v1 record of DEMO-004) are never edited or deleted.

## Screen text (employee)

**Automatic attendance and your location**

Your company uses Smart Geo to collect evidence of your arrival at and departure from your assigned office. Smart Geo is currently operating in shadow mode and does not directly change your official attendance records or payroll calculations.

**What we collect**
- When Smart Geo is enabled, the app collects your phone's location, including latitude, longitude and accuracy. The server compares the reported location with your assigned office's geofence and may flag inconsistencies.
- The time you arrive and leave, and the result of your daily face check.
- Basic details of your phone (model and app version) so we can confirm it is your enrolled phone.

**Why**
We collect this information to maintain records of office arrival and departure events and support attendance-related verification and correction requests.

**Who can see it**
Exact location records on the Smart Geo evidence screen are accessible only to users whose company-assigned roles have permission to view location evidence. Access may also be restricted by branch.

**How long we keep it**
Exact location coordinates are erased after 180 days.

**Your choice**
You can withdraw your Smart Geo consent at any time. After withdrawal, the server rejects further location uploads from your phone for this feature. Contact your HR team to understand the alternative attendance process applicable to you.

[Accept]   [Not now]

## Settings

| Rule | Value |
|---|---|
| `consent_required` | on (switched on in the demo database 2026-12-21) |
| `consent_text_version` | `v1` is active in the demo database; `v2` is proposed and NOT yet set (set it only after the owner approves this text) |
| `location_retention_days` | 180 |
| `rejected_retention_days` | 90 in the wording, but the server refuses under 99 days (corrections reach back that far), so it is left at 0 (keep) and the sentence about rejected records is removed from the wording until the owner picks a number of at least 99 |

These are administrator settings (`PUT admin/rules/`); the code defaults are unchanged (consent off, retention 0 = keep). In the demo (Neon) database consent is required and location retention is 180 days (switched on 2026-12-21), so the nightly job erases coordinates older than that. Other databases are unchanged.

## Open points for legal and HR
- Confirm the lawful basis and notice wording under the Digital Personal Data Protection Act for employee location data.
- Check the local-language versions.
- Confirm how long the attendance record itself must be kept.
- UNRESOLVED HR POLICY QUESTION: what alternative attendance process applies to an employee who withdraws consent. The wording only tells the employee to contact HR. Do not assume manual punch (or any other method) is available until HR confirms it.
- BEFORE SWITCHING TO LIVE MODE: the sentence "Smart Geo is currently operating in shadow mode and does not directly change your official attendance records or payroll calculations" is true only in shadow mode. It must be reviewed, and the consent version changed, before any employee is switched to live mode.
- Not verified: whether the phone app itself stops collecting location after withdrawal (the server rejects uploads; the app side is not confirmed), and whether location can appear anywhere other than the Smart Geo evidence screen (exports, reports) - not audited.
- The exact v1 text that DEMO-004 saw is not stored in this repository (the server keeps only the version label; the app held the text).
