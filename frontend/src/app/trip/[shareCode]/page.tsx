import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { cache } from "react";

import { TripView } from "@/components/trip/TripView";
import { fetchItineraryServer } from "@/lib/api";
import { SITE_NAME } from "@/lib/config";
import { buildShareDescription, buildShareTitle } from "@/lib/share";
import type { Itinerary } from "@/lib/types";

interface PageProps {
  params: Promise<{ shareCode: string }>;
}

// Dùng chung 1 lần fetch cho generateMetadata + page trong cùng request
const getItinerary = cache(async (code: string): Promise<Itinerary | null> => fetchItineraryServer(code));

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { shareCode } = await params;
  const it = await getItinerary(shareCode.toLowerCase()).catch(() => null);
  if (!it) return { title: "Không tìm thấy lịch trình", robots: { index: false } };

  const title = buildShareTitle(it);
  const description = buildShareDescription(it);
  const url = `/trip/${it.share_code}`;
  return {
    title: { absolute: title },
    description,
    alternates: { canonical: url },
    openGraph: { title, description, url, type: "article", siteName: SITE_NAME, locale: "vi_VN" },
    twitter: { card: "summary_large_image", title, description },
    robots: { index: false, follow: false }, // link riêng theo nhóm, không cần index
  };
}

export default async function TripPage({ params }: PageProps) {
  const { shareCode } = await params;
  const it = await getItinerary(shareCode.toLowerCase());
  if (!it) notFound();
  return <TripView key={it.share_code} initial={it} />;
}
