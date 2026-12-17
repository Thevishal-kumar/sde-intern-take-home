// Reference 'now' from backend data/meta.json (2026-12-21T10:00:00+05:30).
export const DATASET_NOW_DATE = "2026-12-21";

export function formatSessionDateTime(isoString) {
  if (!isoString) return "—";
  const d = new Date(isoString);
  if (Number.isNaN(d.getTime())) return isoString;
  return d.toLocaleString("en-IN", {
    timeZone: "Asia/Kolkata",
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: true,
  });
}

export function isMilestoneOverdue(milestone) {
  if (!milestone || milestone.status === "done" || !milestone.due_date) {
    return false;
  }
  return milestone.due_date < DATASET_NOW_DATE;
}

export function toIstIsoDatetime(localDateTimeValue) {
  // Converts HTML datetime-local ("YYYY-MM-DDTHH:mm") to "YYYY-MM-DDTHH:mm:00+05:30"
  if (!localDateTimeValue) return "";
  const trimmed = localDateTimeValue.trim();
  if (trimmed.length === 16) {
    return `${trimmed}:00+05:30`;
  }
  return trimmed;
}
