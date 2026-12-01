/** Cấu hình đọc từ biến môi trường (NEXT_PUBLIC_* được nhúng lúc build). */

export const PUBLIC_API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api").replace(/\/$/, "");

export const SITE_URL = (process.env.NEXT_PUBLIC_SITE_URL ?? "http://localhost:3000").replace(/\/$/, "");

/** URL backend dùng phía server (SSR, generateMetadata, OG image). */
export function serverApiUrl(): string {
  return (process.env.API_INTERNAL_URL ?? PUBLIC_API_URL).replace(/\/$/, "");
}

export const SITE_NAME = "SmartTrip AI";
