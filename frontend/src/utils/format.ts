const inrFormatter = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  maximumFractionDigits: 0,
});

const IST_TIME_ZONE = "Asia/Kolkata";

const orderDateFormatter = new Intl.DateTimeFormat("en-IN", {
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: IST_TIME_ZONE,
});

const istDateKeyFormatter = new Intl.DateTimeFormat("en-CA", {
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  timeZone: IST_TIME_ZONE,
});

const orderDateTimeFormatter = new Intl.DateTimeFormat("en-IN", {
  day: "numeric",
  month: "short",
  year: "numeric",
  hour: "numeric",
  minute: "2-digit",
  hour12: true,
  timeZone: IST_TIME_ZONE,
});

export function formatInr(rupees: number): string {
  return inrFormatter.format(rupees);
}

export function paiseToRupees(paise: number): number {
  return Math.round(paise / 100);
}

function toIstDayNumber(date: Date): number {
  const [y, m, d] = istDateKeyFormatter.format(date).split("-").map(Number);
  return Math.floor(Date.UTC(y, m - 1, d) / 86_400_000);
}

export function formatRelativeOrderDate(iso: string): string {
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return iso;

  const diffDays = toIstDayNumber(new Date()) - toIstDayNumber(parsed);

  if (diffDays === 0) return "Today";
  if (diffDays === 1) return "Yesterday";
  return orderDateFormatter.format(parsed);
}

export function formatOrderTimeIst(iso: string): string {
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return iso;
  return `${orderDateTimeFormatter.format(parsed)} IST`;
}
