import { ImageResponse } from "next/og";

import { fetchItineraryServer } from "@/lib/api";
import { formatDateRange, formatVND } from "@/lib/format";
import { buildShareTitle, tripHighlights } from "@/lib/share";

export const alt = "Lịch trình du lịch SmartTrip AI";
export const size = { width: 1200, height: 630 };
export const contentType = "image/png";

/** Tải font Be Vietnam Pro (chỉ các ký tự cần) để ảnh hiển thị đúng dấu tiếng Việt. */
async function loadFont(text: string, weight: 700 | 500): Promise<ArrayBuffer | null> {
  try {
    const css = await (
      await fetch(
        `https://fonts.googleapis.com/css2?family=Be+Vietnam+Pro:wght@${weight}&text=${encodeURIComponent(text)}`,
      )
    ).text();
    const url = css.match(/src: url\((.+?)\) format\('(opentype|truetype)'\)/)?.[1];
    if (!url) return null;
    const res = await fetch(url);
    return res.ok ? await res.arrayBuffer() : null;
  } catch {
    return null;
  }
}

export default async function OgImage({ params }: { params: Promise<{ shareCode: string }> }) {
  const { shareCode } = await params;
  const it = await fetchItineraryServer(shareCode.toLowerCase()).catch(() => null);

  const title = it ? buildShareTitle(it) : "Lịch trình du lịch tự túc";
  const s = it?.trip_summary;
  const line2 = s
    ? `${formatDateRange(s.start_date, s.end_date)} · ${s.num_travelers} người · Dự kiến ${formatVND(s.estimated_total_vnd)}`
    : "Vừa ngân sách · Né mưa · Đúng giờ mở cửa";
  const highlights = it ? tripHighlights(it, 3) : [];
  const allText = `${title}${line2}${highlights.join("")}SmartTrip AI✓·`;

  const [bold, medium] = await Promise.all([loadFont(allText, 700), loadFont(allText, 500)]);
  const fonts = [
    ...(bold ? [{ name: "BVP", data: bold, weight: 700 as const, style: "normal" as const }] : []),
    ...(medium ? [{ name: "BVP", data: medium, weight: 500 as const, style: "normal" as const }] : []),
  ];

  return new ImageResponse(
    (
      <div
        style={{
          width: "100%",
          height: "100%",
          display: "flex",
          flexDirection: "column",
          justifyContent: "space-between",
          padding: 64,
          background: "linear-gradient(135deg, #064e3b 0%, #059669 55%, #2dd4bf 100%)",
          color: "white",
          fontFamily: fonts.length ? "BVP" : "sans-serif",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 16, fontSize: 30, fontWeight: 700 }}>
          <div
            style={{
              width: 56,
              height: 56,
              borderRadius: 16,
              background: "white",
              color: "#059669",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              fontSize: 34,
            }}
          >
            S
          </div>
          SmartTrip AI
        </div>
        <div style={{ display: "flex", flexDirection: "column", gap: 20 }}>
          <div style={{ fontSize: 60, fontWeight: 700, lineHeight: 1.15 }}>{title}</div>
          <div style={{ fontSize: 30, fontWeight: 500, opacity: 0.92 }}>{line2}</div>
          {highlights.length > 0 && (
            <div style={{ display: "flex", gap: 12, flexWrap: "wrap" }}>
              {highlights.map((h) => (
                <div
                  key={h}
                  style={{
                    display: "flex",
                    fontSize: 24,
                    fontWeight: 500,
                    padding: "8px 18px",
                    borderRadius: 999,
                    background: "rgba(255,255,255,0.18)",
                  }}
                >
                  {h}
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    ),
    { ...size, fonts: fonts.length ? fonts : undefined },
  );
}
