"use client";

import { Users } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { SearchBox } from "@/components/search-box";
import { Badge, Card, Empty, ErrorBanner, Skeleton } from "@/components/ui";
import { count } from "@/lib/format";
import { useApi } from "@/lib/use-api";

function Inner() {
  const sp = useSearchParams();
  const router = useRouter();
  const q = sp.get("q") || "";
  const { data, loading, error, reload } = useApi<any[]>(`/api/companies?q=${encodeURIComponent(q)}&limit=60`);
  return (
    <div className="page">
      <h1 className="h1">Competitor intelligence</h1>
      <p className="mt-1 text-sm text-muted-foreground">Look up any bidder's government tender record: wins, losses, buyers, rivals and L1 prices.</p>
      <div className="mt-4 max-w-3xl"><SearchBox initial={q} onSearch={(v) => router.replace(`/companies?q=${encodeURIComponent(v)}`)} placeholder="Company name or GSTIN" /></div>
      <div className="mt-5">
        {error && <ErrorBanner message={error} onRetry={reload} />}
        {loading && <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">{Array.from({ length: 9 }).map((_, i) => <Skeleton key={i} className="h-24" />)}</div>}
        {data && !data.length && <Empty icon={<Users className="h-6 w-6" />} title="No companies found">Companies appear here once they show up in published bid results.</Empty>}
        {data && data.length > 0 && (
          <>
            <p className="mb-2 text-sm text-muted-foreground">{q ? `${data.length} matches` : "Most active bidders"}</p>
            <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
              {data.map((c) => (
                <Link key={c.id} href={`/companies/${c.id}`}>
                  <Card className="h-full p-4 transition-shadow hover:shadow-md">
                    <div className="flex items-start justify-between gap-2"><div className="font-semibold leading-snug">{c.name}</div>{c.data_origin === "synthetic" && <Badge tone="violet">Demo</Badge>}</div>
                    <div className="mt-1 text-xs text-muted-foreground">{[c.business_category, c.state].filter(Boolean).join(" · ")}</div>
                    <div className="mt-3 flex gap-4 text-sm"><span><span className="font-semibold num">{count(c.bids)}</span> bids</span><span><span className="font-semibold num">{count(c.wins)}</span> won</span>{c.is_msme && <Badge tone="slate">MSME</Badge>}</div>
                  </Card>
                </Link>
              ))}
            </div>
          </>
        )}
      </div>
    </div>
  );
}

export default function CompaniesPage() {
  return <Suspense><Inner /></Suspense>;
}
