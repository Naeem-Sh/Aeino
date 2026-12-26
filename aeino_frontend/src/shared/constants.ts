// Currency conversion: 1 Toman = 10 Rials (fixed by Iranian monetary system).
export const RIAL_PER_TOMAN = 10

// How many guests the invite page previews before handing off to the full
// list page. A layout decision, not a policy one — the cap on how many guests a
// ceremony may actually have is a SYSTEM_SETTING the backend reports as
// `max_recipients`.
export const RECIPIENT_PREVIEW_COUNT = 5

// How often the avatar badge re-reads the unread count. A message arrives from
// a scheduler job — nothing the browser does triggers it — so this poll is the
// only way an open tab learns about one. Sixty seconds is the compromise: a
// COUNT(*) per user per minute is cheap, and an invitation that shows up a
// minute late is still a surprise the guest notices.
export const INBOX_UNREAD_POLL_MS = 60_000

// How often a screen showing an in-flight invitation dispatch re-reads it.
// Polling stops the moment no order is `paid` or `sending`, so this only ever
// runs while the numbers are actually moving.
export const INVITE_DISPATCH_POLL_MS = 10_000