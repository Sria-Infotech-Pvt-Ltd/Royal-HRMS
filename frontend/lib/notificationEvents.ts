// A page that changes the person's notifications outside the bell (for example opening an announcement, which marks its bell item
// read on the server) announces it with this event; useNotifications listens and refreshes the unread badge straight away instead of
// waiting for its next poll.

export const NOTIFICATIONS_CHANGED_EVENT = "notifications:changed";

export function announceNotificationsChanged(): void {
  if (typeof window === "undefined") return;
  window.dispatchEvent(new CustomEvent(NOTIFICATIONS_CHANGED_EVENT));
}
