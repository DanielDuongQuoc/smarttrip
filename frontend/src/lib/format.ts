/** Định dạng hiển thị (chỉ HIỂN THỊ số từ API, không tự tính tiền). */

const nf = new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 0 });

/** 3500000 -> "3.500.000đ" */
export function formatVND(n: number): string {
  return `${nf.format(Math.round(n))}đ`;
}

/** 3500000 -> "3,5 tr" · 850000 -> "850k" */
export function formatVNDShort(n: number): string {
  const abs = Math.abs(n);
  if (abs >= 1_000_000) {
    const v = abs / 1_000_000;
    return `${n < 0 ? "-" : ""}${v.toLocaleString("vi-VN", { maximumFractionDigits: v >= 10 ? 0 : 1 })} tr`;
  }
  if (abs >= 1_000) return `${n < 0 ? "-" : ""}${Math.round(abs / 1_000)}k`;
  return `${n}đ`;
}

/** Giữ lại chữ số từ ô nhập tiền: "3.500.000đ" -> 3500000 */
export function parseVNDInput(raw: string): number {
  const digits = raw.replace(/\D/g, "");
  return digits ? Number(digits) : 0;
}

export function formatKm(km: number): string {
  return `${km.toLocaleString("vi-VN", { maximumFractionDigits: km < 10 ? 1 : 0 })} km`;
}

export function formatDuration(mins: number): string {
  if (mins < 60) return `${mins} phút`;
  const h = Math.floor(mins / 60);
  const m = mins % 60;
  return m ? `${h} giờ ${m} phút` : `${h} giờ`;
}

// ------------------------------------------------------------------ ngày (chuỗi ISO, không lệch múi giờ)
function parseISO(d: string): Date {
  const [y, m, day] = d.split("-").map(Number);
  return new Date(Date.UTC(y ?? 1970, (m ?? 1) - 1, day ?? 1));
}

function toISO(d: Date): string {
  return d.toISOString().slice(0, 10);
}

/** Ngày hôm nay theo giờ Việt Nam, dạng YYYY-MM-DD. */
export function todayVN(): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Ho_Chi_Minh" }).format(new Date());
}

export function addDays(iso: string, days: number): string {
  const d = parseISO(iso);
  d.setUTCDate(d.getUTCDate() + days);
  return toISO(d);
}

export function diffDays(fromIso: string, toIso: string): number {
  return Math.round((parseISO(toIso).getTime() - parseISO(fromIso).getTime()) / 86_400_000);
}

/** "2026-12-08" -> "08/12" */
export function formatDayMonth(iso: string): string {
  const [, m, d] = iso.split("-");
  return `${d}/${m}`;
}

/** "08/12 – 10/12/2026" */
export function formatDateRange(startIso: string, endIso: string): string {
  const year = endIso.slice(0, 4);
  return startIso === endIso
    ? `${formatDayMonth(startIso)}/${year}`
    : `${formatDayMonth(startIso)} – ${formatDayMonth(endIso)}/${year}`;
}

const SHORT_WEEKDAYS = ["CN", "T2", "T3", "T4", "T5", "T6", "T7"];

export function shortWeekday(iso: string): string {
  return SHORT_WEEKDAYS[parseISO(iso).getUTCDay()] ?? "";
}
