# Push reminders: Firebase setup (for the person who owns the Firebase project)

Decision (owner, 2026-12-15): use the company's existing Firebase credentials. The key file is kept as a file outside the code folder, readable only by the app. Nothing secret goes in git, in the database, or in chat.

## Steps
1. In the existing Firebase project, confirm Cloud Messaging (FCM HTTP v1) is enabled and note the **project id**.
2. Use a service account that can send messages (role "Firebase Cloud Messaging API Admin" or narrower). Prefer a dedicated service account for this feature, so it can be revoked on its own. Download its JSON key once.
3. Copy the key file to the server, outside the repository (for example under the deployment's secrets folder). Owner: the app's user. Permissions: read-only for that user, nobody else. Never commit it; `.gitignore` must keep key files out.
4. Set two environment variables for the backend (values are not stored in code):
   - `AUTO_ATTENDANCE_FCM_PROJECT_ID` = the project id
   - `AUTO_ATTENDANCE_FCM_CREDENTIALS_FILE` = the full path to the key file
5. Restart the backend and the Celery worker and beat.
6. The mobile team sets the app's Firebase `projectId`, `environment` and `appId` constants to the same project. The Android app must be registered in that project.
7. Turn the feature on with the administrator rule `push_reminders_enabled` (`PUT admin/rules/`). Until then nothing is sent.
8. Test with one synthetic employee on one real phone: arrive, skip the face check, and confirm a generic push arrives after the first delay (6 minutes by default), then stops after the face check.

## Safety
- Push text is generic: no name, place or attendance detail.
- The key can be replaced by swapping the file and restarting. If it leaks, disable the service account key in Google Cloud and create a new one.
- Registered phone addresses are removed on sign-out, device revoke and consent withdrawal.
- If either setting is empty, the sender does nothing and records no push.

## Open
- Name two company administrators for the Firebase project so access survives staff changes.
- Confirm the existing project's Android app id matches the one the mobile team will ship.
