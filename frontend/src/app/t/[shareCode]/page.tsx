import { redirect } from "next/navigation";

/** Link rút gọn /t/dl-xxxxx -> /trip/dl-xxxxx */
export default async function ShortLink({ params }: { params: Promise<{ shareCode: string }> }) {
  const { shareCode } = await params;
  redirect(`/trip/${encodeURIComponent(shareCode.toLowerCase())}`);
}
