"use client";

import { Building2 } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { SearchBox } from "@/components/search-box";
import { Badge, Card, Empty, ErrorBanner, Select, Skeleton } from "@/components/ui";
import { count, inr } from "@/lib/format";
import { useApi } from "@/lib/use-api";

const STATES = ["Andhra Pradesh", "Assam", "Bihar", "Chhattisgarh", "Delhi", "Gujarat", "Haryana", "Jharkhand", "Karnataka", "Kerala", "Madhya Pradesh", "Maharashtra", "Odisha", "Punjab", "Rajasthan", "Tamil Nadu", "Telangana", "Uttar Pradesh", "Uttarakhand", "West Bengal"];

function Inner() {
  const sp = useSearchParams();
  const router = useRouter();
  const q = sp.get("q") || "";
  const state = sp.get("state") || "";
  const { data, loading, error, reload } = useApi<any[]>(`/api/buyers?q=${encodeURIComponent(q)}${state ? `&state=${encodeURIComponent(state)}` : ""}&limit=60`);
  const go = (nq: string, ns: string) => router.replace(`/buyers?q=${encodeURIComponent(nq)}${ns ? `&state=${encodeURIComponent(ns)}` : ""}`);
  return (
    <div className="page">
      <h1 className="h1">Government buyers</h1>
      <p className="mt-1 text-sm text-muted-foreground">Procurement history, suppliers and open tenders of departments, PSUs and local bodies.</p>
      <div className="mt-4 flex max-w-4xl flex-col gap-2 sm:flex-row">
        <div className="flex-1"><SearchBox initial={q} onSearch={(v) => go(v, state)} placeholder="Organisation name or short name (e.g. CPWD, NHAI)" /></div>
        <Select value={state} onChange={(e) => go(q, e.target.value)} aria-label="State" className="h-10"><option value="">All states</option>{STATES.map((s) => <option key={s}>{s}</option>)}</Select>
      </div>
      <div className="mt-5">
        {error && <ErrorBanner message={error} onRetry={reload} />}
        {loading && <div className="grid gap-3 md:grid-cols-3">{Array.from({ length: 9 }).map((_, i) => <Skeleton key={i} className="h-24" />)}</div>}
        {data && !data.length && <Empty icon={<Building2 className="h-6 w-6" />} title="No organisations found" />}
        {data && data.length > 0 && (
          <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
            {data.map((b) => (
              <Link key={b.id} href={`/buyers/${b.slug}`}>
                <Card className="h-full p-4 transition-shadow hover:shadow-md">
                  <div className="font-semibold leading-snug">{b.name}</div>
                  <div className="mt-1 flex flex-wrap gap-1.5"><Badge tone="slate" className="capitalize">{b.kind.replace("_", " ")}</Badge>{b.state && <Badge>{b.state}</Badge>}</div>
                  <div className="mt-3 flex gap-4 text-sm"><span><span className="font-semibold num">{count(b.tenders)}</span> tenders</span><span className="text-muted-foreground num">{inr(b.value, { fallback: "—" })}</span></div>
                </Card>
              </Link>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

export default function BuyersPage() {
  return <Suspense><Inner /></Suspense>;
}
