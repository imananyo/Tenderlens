"use client";

import { Suspense } from "react";

import { TenderSearch } from "@/components/tender-search";
import { Badge, Card, Skeleton } from "@/components/ui";
import { date } from "@/lib/format";
import { useApi } from "@/lib/use-api";

function Sources({ sources }: { sources: any[] }) {
  return (
    <Card className="mt-4 p-4">
      <div className="text-sm font-semibold">Integrated sources</div>
      <p className="mt-0.5 text-xs text-muted-foreground">We only list sources we actually ingest. Disabled sources are waiting for a verified, permitted access method.</p>
      <div className="mt-3 grid gap-2 md:grid-cols-2 lg:grid-cols-4">
        {sources.map((s) => (
          <div key={s.key} className="rounded-md border p-3 text-sm">
            <div className="flex items-center justify-between gap-2"><span className="font-medium">{s.name}</span>{s.enabled ? <Badge tone="green">Live</Badge> : <Badge>Not integrated</Badge>}</div>
            <div className="mt-1 text-xs text-muted-foreground">{s.enabled ? `${s.records} notices · updated ${date(s.last_success_at, true)}` : s.notes}</div>
          </div>
        ))}
      </div>
    </Card>
  );
}

export default function GlobalPage() {
  const { data } = useApi<any>("/api/global/options");
  if (!data) return <div className="page"><Skeleton className="h-10 w-1/3" /><Skeleton className="mt-4 h-40" /></div>;
  return (
    <div>
      <div className="mx-auto max-w-[1400px] px-4 pt-6 md:px-6"><Sources sources={data.sources} /></div>
      <Suspense>
        <TenderSearch preset={{
          title: "Global tenders",
          subtitle: `International opportunities from ${data.integrated_sources.join(", ") || "no live sources yet"}${data.countries.length ? ` across ${data.countries.length} countries` : ""}.`,
          defaultStatuses: ["active"], scope: "global", globalOptions: data,
        }} />
      </Suspense>
    </div>
  );
}
