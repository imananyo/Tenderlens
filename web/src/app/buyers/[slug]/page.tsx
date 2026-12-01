"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import * as React from "react";

import { BarList, ChartCard, Donut, IndiaTileMap, Kpi, TrendChart } from "@/components/charts";
import { TenderRowsTable } from "@/components/tender";
import { Badge, Button, Card, CardHeader, Empty, ErrorBanner, Select, Skeleton, Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui";
import { count, inr, monthLabel } from "@/lib/format";
import { useApi } from "@/lib/use-api";

export default function BuyerProfile() {
  const { slug } = useParams<{ slug: string }>();
  const [win, setWin] = React.useState("12m");
  const { data: p, loading, error, reload } = useApi<any>(`/api/buyers/${slug}?window=${win}`);
  if (loading && !p) return <div className="page space-y-3"><Skeleton className="h-8 w-1/2" /><div className="grid gap-3 md:grid-cols-4">{Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-24" />)}</div></div>;
  if (error) return <div className="page"><ErrorBanner message={error} onRetry={reload} /></div>;
  if (!p) return null;
  const m = p.market;
  return (
    <div className="page">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="h1">{p.buyer.name}</h1>
          <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-sm text-muted-foreground">
            <Badge tone="slate" className="capitalize">{p.buyer.kind.replace("_", " ")}</Badge>{p.buyer.state && <Badge>{p.buyer.state}</Badge>}
            {p.parent && <span>Part of <Link href={`/buyers/${p.parent.slug}`} className="link">{p.parent.name}</Link></span>}
          </div>
        </div>
        <div className="flex gap-2">
          <Select value={win} onChange={(e) => setWin(e.target.value)} aria-label="Period"><option value="3m">Last 3 months</option><option value="6m">Last 6 months</option><option value="12m">Last 12 months</option><option value="all">All time</option></Select>
          <Button asChild variant="outline"><Link href={`/tenders?q=${encodeURIComponent(p.buyer.name)}`}>All tenders</Link></Button>
        </div>
      </div>

      <div className="mt-5 grid grid-cols-2 gap-3 lg:grid-cols-5">
        <Kpi label="Tenders published" value={count(m.tenders)} sub={inr(m.total_value, { fallback: "—" })} />
        <Kpi label="Active" value={count(m.active.count)} sub={inr(m.active.value, { fallback: "—" })} />
        <Kpi label="Under evaluation" value={count(m.under_evaluation.count)} sub={inr(m.under_evaluation.value, { fallback: "—" })} />
        <Kpi label="Awarded (AOC)" value={count(m.awarded.count)} sub={inr(m.awarded.value, { fallback: "—" })} />
        <Kpi label="Avg contract size" value={inr(p.avg_contract_size, { fallback: "—" })} sub={`${count(p.awarded_contracts)} awarded contracts`} />
      </div>

      <Tabs defaultValue="overview" className="mt-6">
        <TabsList>
          <TabsTrigger value="overview">Overview</TabsTrigger>
          <TabsTrigger value="active">Active tenders ({p.active_tenders.length})</TabsTrigger>
          <TabsTrigger value="suppliers">Suppliers & bidders</TabsTrigger>
          <TabsTrigger value="feed">Tender feed</TabsTrigger>
        </TabsList>
        <TabsContent value="overview" className="grid gap-3 pt-4 lg:grid-cols-2">
          <ChartCard title="Tender lifecycle" insight={p.insights.market} table={{ headers: ["Stage", "Tenders"], rows: [["Active", m.active.count], ["Under evaluation", m.under_evaluation.count], ["Awarded", m.awarded.count], ["Closed", m.closed.count]] }}>
            <Donut items={[{ label: "Active", value: m.active.count }, { label: "Under evaluation", value: m.under_evaluation.count }, { label: "Awarded", value: m.awarded.count }, { label: "Closed / cancelled", value: m.closed.count + m.cancelled.count }]} centerLabel="tenders" />
          </ChartCard>
          <ChartCard title="Monthly procurement activity" table={{ headers: ["Month", "Tenders", "Value"], rows: p.monthly.map((x: any) => [monthLabel(x.month), x.count, inr(x.value)]) }}>
            <TrendChart data={p.monthly} />
          </ChartCard>
          <ChartCard title="Product categories" table={{ headers: ["Category", "Tenders", "Value"], rows: p.categories.map((c: any) => [c.name, c.count, inr(c.value)]) }}>
            <BarList items={p.categories.map((c: any) => ({ label: c.name, value: c.count }))} valueFormat={(v) => `${count(v)} tenders`} />
          </ChartCard>
          <ChartCard title="State-wise procurement" table={{ headers: ["State", "Tenders", "Value"], rows: p.states.map((s: any) => [s.state, s.count, inr(s.value)]) }}>
            {p.states.length > 1 ? <IndiaTileMap data={p.states} metric="count" /> : <BarList items={p.states.map((s: any) => ({ label: s.state, value: s.count }))} valueFormat={(v) => `${count(v)} tenders`} />}
          </ChartCard>
        </TabsContent>
        <TabsContent value="active" className="pt-4">{p.active_tenders.length ? <TenderRowsTable items={p.active_tenders} /> : <Empty title="No active tenders right now" />}</TabsContent>
        <TabsContent value="suppliers" className="grid gap-3 pt-4 lg:grid-cols-2">
          <Card>
            <CardHeader title="Major suppliers" subtitle="Companies awarded contracts by this organisation" />
            <div className="p-4"><BarList items={p.major_suppliers.map((s: any) => ({ label: s.name, value: s.value, key: s.id, sub: `${s.contracts} contracts` }))} href={(i) => `/companies/${i.key}`} secondary={(i) => i.sub} /></div>
          </Card>
          <Card>
            <CardHeader title="Most frequent bidders" />
            <div className="p-4"><BarList items={p.top_bidders.map((s: any) => ({ label: s.name, value: s.participated, key: s.id, sub: `${s.won} won` }))} valueFormat={(v) => `${count(v)} bids`} href={(i) => `/companies/${i.key}`} secondary={(i) => i.sub} /></div>
          </Card>
        </TabsContent>
        <TabsContent value="feed" className="pt-4"><TenderRowsTable items={p.feed} /></TabsContent>
      </Tabs>
    </div>
  );
}
