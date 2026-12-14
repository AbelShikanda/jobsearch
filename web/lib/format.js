/* Small, locale-aware formatting helpers. */

export function formatNumber(value, options = {}) {
  const number = Number(value);
  if (!Number.isFinite(number)) return "—";
  return new Intl.NumberFormat(undefined, options).format(number);
}

export function formatDate(value, options = {}) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  const hasOptions = options && Object.keys(options).length > 0;
  let preference = "";
  try {
    preference = hasOptions ? "" : (window.localStorage.getItem("lf-date-format") || "");
  } catch (error) {
    preference = "";
  }
  if (preference === "iso" && !hasOptions) {
    return date.toISOString().slice(0, 10);
  }
  if (preference === "relative" && !hasOptions) {
    return relativeTime(value);
  }
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: preference === "locale_long" ? "long" : "medium",
    ...options,
  }).format(date);
}

export function relativeTime(value) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  const seconds = Math.round((date.getTime() - Date.now()) / 1000);
  const formatter = new Intl.RelativeTimeFormat(undefined, { numeric: "auto" });
  const units = [
    ["year", 31536000],
    ["month", 2592000],
    ["week", 604800],
    ["day", 86400],
    ["hour", 3600],
    ["minute", 60],
  ];
  for (const [unit, size] of units) {
    if (Math.abs(seconds) >= size) {
      return formatter.format(Math.round(seconds / size), unit);
    }
  }
  return formatter.format(seconds, "second");
}

export function truncate(value, length = 80) {
  const text = String(value == null ? "" : value);
  return text.length > length ? `${text.slice(0, Math.max(0, length - 1))}…` : text;
}

export function titleCase(value) {
  return String(value == null ? "" : value)
    .replace(/[_-]+/g, " ")
    .replace(/\b\w/g, (chars) => chars.toUpperCase());
}

export function initials(value) {
  return String(value == null ? "" : value)
    .trim()
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0].toUpperCase())
    .join("");
}

export function pluralize(count, singular, plural = `${singular}s`) {
  return `${formatNumber(count)} ${Number(count) === 1 ? singular : plural}`;
}
