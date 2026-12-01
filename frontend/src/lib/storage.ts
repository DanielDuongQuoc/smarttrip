/** Lưu trữ phía trình duyệt (không cần đăng nhập): owner_token, lịch trình gần đây, cờ khóa. */

const TOKENS_KEY = "smarttrip:owner_tokens";
const RECENT_KEY = "smarttrip:recent_trips";
const LOCKS_PREFIX = "smarttrip:locks:";
const MAX_RECENT = 8;

export interface RecentTrip {
  share_code: string;
  title: string;
  subtitle: string;
  saved_at: string;
}

function read<T>(key: string, fallback: T): T {
  if (typeof window === "undefined") return fallback;
  try {
    const raw = window.localStorage.getItem(key);
    return raw ? (JSON.parse(raw) as T) : fallback;
  } catch {
    return fallback;
  }
}

function write(key: string, value: unknown): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(key, JSON.stringify(value));
  } catch {
    /* hết dung lượng / chế độ riêng tư — bỏ qua */
  }
}

export function getOwnerToken(code: string): string | null {
  return read<Record<string, string>>(TOKENS_KEY, {})[code] ?? null;
}

export function saveOwnerToken(code: string, token: string): void {
  write(TOKENS_KEY, { ...read<Record<string, string>>(TOKENS_KEY, {}), [code]: token });
}

export function getRecentTrips(): RecentTrip[] {
  return read<RecentTrip[]>(RECENT_KEY, []);
}

export function addRecentTrip(trip: Omit<RecentTrip, "saved_at">): void {
  const list = getRecentTrips().filter((t) => t.share_code !== trip.share_code);
  write(RECENT_KEY, [{ ...trip, saved_at: new Date().toISOString() }, ...list].slice(0, MAX_RECENT));
}

export function getLocalLocks(code: string): string[] | null {
  return read<string[] | null>(LOCKS_PREFIX + code, null);
}

export function saveLocalLocks(code: string, slotIds: Iterable<string>): void {
  write(LOCKS_PREFIX + code, Array.from(slotIds));
}
