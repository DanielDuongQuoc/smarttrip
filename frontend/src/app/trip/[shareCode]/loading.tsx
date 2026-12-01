import { Skeleton } from "@/components/ui/Skeleton";

export default function TripLoading() {
  return (
    <main className="mx-auto max-w-md space-y-4 px-4 pt-5" aria-busy="true" aria-label="Đang tải lịch trình">
      <Skeleton className="h-6 w-24" />
      <Skeleton className="h-9 w-3/4" />
      <Skeleton className="h-44 w-full rounded-3xl" />
      <div className="flex gap-2">
        <Skeleton className="h-10 w-24 rounded-full" />
        <Skeleton className="h-10 w-24 rounded-full" />
        <Skeleton className="h-10 w-24 rounded-full" />
      </div>
      <Skeleton className="h-28 w-full rounded-3xl" />
      <Skeleton className="h-40 w-full rounded-2xl" />
      <Skeleton className="h-40 w-full rounded-2xl" />
    </main>
  );
}
