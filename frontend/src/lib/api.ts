/** API client — mọi lời gọi backend đi qua đây (không gọi fetch rải rác). */

import { PUBLIC_API_URL, serverApiUrl } from "@/lib/config";
import type {
  AlternativesResponse,
  ApiErrorBody,
  Destination,
  GenerateRequest,
  Itinerary,
  RecalculateRequest,
} from "@/lib/types";

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status: number,
    public readonly code: string,
    public readonly details: Record<string, unknown> = {},
    public readonly retryAfterS: number | null = null,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

type RequestOptions = RequestInit & { next?: { revalidate?: number | false; tags?: string[] } };

async function request<T>(base: string, path: string, init: RequestOptions = {}): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${base}${path}`, {
      ...init,
      headers: { Accept: "application/json", ...(init.body ? { "Content-Type": "application/json" } : {}), ...init.headers },
    });
  } catch {
    throw new ApiError("Không kết nối được máy chủ. Kiểm tra mạng và thử lại.", 0, "NETWORK_ERROR");
  }
  if (res.ok) return (await res.json()) as T;

  let body: ApiErrorBody | null = null;
  try {
    body = (await res.json()) as ApiErrorBody;
  } catch {
    /* body không phải JSON */
  }
  const err = body?.error;
  const retryAfter = Number(res.headers.get("Retry-After")) || null;
  let message = err?.message ?? `Lỗi máy chủ (${res.status})`;
  if (err?.code === "VALIDATION_ERROR") {
    const first = (err.details?.errors as { msg?: string }[] | undefined)?.[0]?.msg;
    if (first) message = first.replace(/^Value error, /, "");
  }
  throw new ApiError(message, res.status, err?.code ?? "HTTP_ERROR", err?.details ?? {}, retryAfter);
}

export function errorMessage(err: unknown): string {
  if (err instanceof ApiError) return err.message;
  return "Đã có lỗi xảy ra, vui lòng thử lại.";
}

// ----------------------------------------------------------------- client (trình duyệt)
export const api = {
  listDestinations: () => request<Destination[]>(PUBLIC_API_URL, "/destinations"),

  generate: (body: GenerateRequest) =>
    request<Itinerary>(PUBLIC_API_URL, "/itineraries/generate", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  getItinerary: (code: string) =>
    request<Itinerary>(PUBLIC_API_URL, `/itineraries/${encodeURIComponent(code)}`, { cache: "no-store" }),

  recalculate: (code: string, body: RecalculateRequest, ownerToken?: string | null) =>
    request<Itinerary>(PUBLIC_API_URL, `/itineraries/${encodeURIComponent(code)}/recalculate`, {
      method: "POST",
      body: JSON.stringify(body),
      headers: ownerToken ? { "X-Owner-Token": ownerToken } : undefined,
    }),

  alternatives: (code: string, slotId: string, signal?: AbortSignal) =>
    request<AlternativesResponse>(
      PUBLIC_API_URL,
      `/places/alternatives?${new URLSearchParams({ share_code: code, slot_id: slotId, limit: "5", radius_km: "3" })}`,
      { signal, cache: "no-store" },
    ),
};

// ----------------------------------------------------------------- server (SSR / metadata)
export async function fetchDestinationsServer(): Promise<Destination[]> {
  return request<Destination[]>(serverApiUrl(), "/destinations", { next: { revalidate: 300 } });
}

/** Trả null nếu không tồn tại (404); ném lỗi với các lỗi khác. */
export async function fetchItineraryServer(code: string): Promise<Itinerary | null> {
  try {
    return await request<Itinerary>(serverApiUrl(), `/itineraries/${encodeURIComponent(code)}`, {
      cache: "no-store",
    });
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) return null;
    throw e;
  }
}
