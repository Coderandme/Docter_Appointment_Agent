// Date/time helpers. The API sends local times like "2026-11-27T15:00"
// (no timezone), which `new Date()` reads as local time.

const pad = (n) => String(n).padStart(2, "0");

export const dayKey = (isoDateTime) => isoDateTime.slice(0, 10);

const toKey = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;

/** "2026-11-27" -> { top: "Tomorrow" | "Fri", bottom: "27 Nov" } */
export function dayLabel(key) {
  const today = new Date();
  const tomorrow = new Date();
  tomorrow.setDate(today.getDate() + 1);
  const relative = key === toKey(today) ? "Today" : key === toKey(tomorrow) ? "Tomorrow" : null;
  const d = new Date(`${key}T00:00`);
  return {
    top: relative ?? d.toLocaleDateString("en-GB", { weekday: "short" }),
    bottom: d.toLocaleDateString("en-GB", { day: "numeric", month: "short" }),
  };
}

/** "2026-11-27T15:00" -> "3:00 pm" */
export function time12(isoDateTime) {
  const d = new Date(isoDateTime);
  const h = d.getHours() % 12 || 12;
  return `${h}:${pad(d.getMinutes())} ${d.getHours() < 12 ? "am" : "pm"}`;
}

/** "2026-11-27T15:00" -> "Fri 27 Nov" */
export function shortDate(isoDateTime) {
  return new Date(isoDateTime).toLocaleDateString("en-GB", {
    weekday: "short",
    day: "numeric",
    month: "short",
  });
}

export const longToday = () =>
  new Date().toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" });

/** seconds -> "01:07" */
export const clock = (s) => `${pad(Math.floor(s / 60))}:${pad(s % 60)}`;

/** "Dr. Ananya Sharma" -> "AS" */
export const initials = (name) =>
  name
    .replace(/^Dr\.?\s*/, "")
    .split(" ")
    .map((w) => w[0])
    .join("")
    .slice(0, 2);
