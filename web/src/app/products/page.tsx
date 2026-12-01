"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import * as React from "react";
import { Suspense } from "react";
import { CartesianGrid, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis } from "recharts";

import { BarList, ChartCard, IndiaTileMap, Kpi, NoData, TrendChart } from "@/components/charts";
import { SearchBox } from "@/components/search-box";
import { TenderRowsTable } from "@/components/tender";
import { Badge, Card, CardHeader, Empty, ErrorBanner, Skeleton, Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui";
import { count, date, inr, monthLabel } from "@/lib/format";
import { useApi } from "@/lib/use-api";

function PriceScatter({ points }: { points: any[] }) {
  const units = Array.from(new Set(points.map((p) => p.unit)));
  const [unit, setUnit] = React.useState(units[0]);
  React.useEffect(() => { setUnit(units[0]); }, [points.length]); // eslint-disable-line react-hooks/exhaustive-deps
  const data = points.filter((p) => p.unit === unit).map((p) => ({ x: new Date(p.date).getTime(), y: p.price, d: p.description }));
  if (!data.length) return <NoData text="No winning unit prices recorded yet." />;
  return (
    <div>
      {units.length > 1 && <div className="mb-2 flex flex-wrap gap-1">{units.map((u) => <button key={u} onClick={() => setUnit(u)} className={`rounded-full border px-2 py-0.5 text-xs ${u === unit ? "border-accent text-accent" : ""}`}>per {u}</button>)}</div>}
      <ResponsiveContainer width="100%" height={240}>
        <ScatterChart margin={{ top: 6, right: 8, bottom: 0, left: 0 }}>
          <CartesianGrid stroke="var(--chart-grid)" />
          <XAxis type="number" dataKey="x" domain={["auto", "auto"]} tickFormatter={(v) => new Date(v).toLocaleDateString("en-IN", { month: "short", year: "2-digit" })} stroke="var(--chart-ink)" fontSize={11} tickLine={false} />
          <YAxis type="number" dataKey="y" tickFormatter={(v) => inr(v)} stroke="var(--chart-ink)" fontSize={11} width={64} tickLine={false} />
          <Tooltip content={({ active, payload }: any) => active && payload?.length ? (
            <div className="rounded-md border bg-card px-3 py-2 text-xs shadow-lg"><div className="font-medium">{inr(payload[0].payload.y, { compact: false })} per {unit}</div><div className="text-muted-foreground">{new Date(payload[0].payload.x).toLocaleDateString("en-IN")}</div><div className="max-w-[220px]">{payload[0].payload.d}</div></div>) : null} />
          <Scatter data={data} fill="var(--series-1)" stroke="hsl(var(--card))" strokeWidth={1.5} />
        </ScatterChart>
      </ResponsiveContainer>
    </div>
  );
}

function ProductView({ q }: { q: string }) {
  const { data: p, loading, error, reload } = useApi<any>(q ? `/api/products?q=${encodeURIComponent(q)}&window=24m` : null);
  if (!q) return <Empty title="Search a product to see government demand">Try “laptop”, “solar module”, “DI pipe”, “LED street light”, “ventilator”.</Empty>;
  if (loading && !p) return <div className="grid gap-3 md:grid-cols-4">{Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-24" />)}</div>;
  if (error) return <ErrorBanner message={error} onRetry={reload} />;
  if (!p || !p.tender_count) return <Empty title={`No tenders mention “${q}”`}>Try a broader product name.</Empty>;
  const o = p.opportunity;
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Kpi label="Tenders (24 months)" value={count(p.tender_count)} sub={`${count(p.boq_lines)} item lines mention it`} />
        {p.total_value ? <Kpi label="Total tender value" value={inr(p.total_value)} /> : <Kpi label="Quantity demanded" value={count(p.quantity_demanded || 0)} sub="units across matching bids (GeM)" />}
        <Kpi label="Open right now" value={count(p.open_tenders.length)} sub={inr(p.open_value, { fallback: "—" })} />
        <Kpi label="Opportunity score" value={o.score != null ? `${o.score}/100` : "—"} sub={`Demand ${o.growth_90d >= 0 ? "+" : ""}${o.growth_90d}% (90 days)`} footnote={`Score = open value + demand growth − competition (avg ${o.avg_bidders ?? "—"} bidders). An indicator, not advice.`} />
      </div>
      <div className="grid gap-3 lg:grid-cols-2">
        <ChartCard title="Demand over time" table={{ headers: ["Month", "Tenders", "Value"], rows: p.monthly.map((x: any) => [monthLabel(x.month), x.count, inr(x.value)]) }}><TrendChart data={p.monthly} /></ChartCard>
        <ChartCard title="Winning unit prices" insight="Each dot is an L1 bidder's unit price on a BOQ line.">
          <PriceScatter points={p.price_points} />
        </ChartCard>
        <Card>
          <CardHeader title="Historical purchase prices" subtitle="Unit prices from GeM results: awarded L1 (winning) and lowest offers still under evaluation" />
          <div className="overflow-x-auto"><table className="w-full min-w-[520px] text-sm">
            <thead className="bg-muted/60 text-left text-xs uppercase text-muted-foreground"><tr><th className="px-4 py-2">Unit</th><th className="px-4 py-2 text-right">Est. median</th><th className="px-4 py-2 text-right">L1 offered median</th><th className="px-4 py-2 text-right">Winning min</th><th className="px-4 py-2 text-right">Winning median</th><th className="px-4 py-2 text-right">Winning max</th><th className="px-4 py-2 text-right">n</th></tr></thead>
            <tbody>{p.price_table.map((r: any) => <tr key={r.unit} className="border-t"><td className="px-4 py-2">per {r.unit}</td><td className="px-4 py-2 text-right num">{inr(r.estimated?.median, { compact: false, fallback: "—" })}</td><td className="px-4 py-2 text-right num" title={r.l1_offered ? `${r.l1_offered.n} bids under evaluation` : undefined}>{inr(r.l1_offered?.median, { compact: false, fallback: "—" })}</td><td className="px-4 py-2 text-right num">{inr(r.winning?.min, { compact: false, fallback: "—" })}</td><td className="px-4 py-2 text-right font-medium num">{inr(r.winning?.median, { compact: false, fallback: "—" })}</td><td className="px-4 py-2 text-right num">{inr(r.winning?.max, { compact: false, fallback: "—" })}</td><td className="px-4 py-2 text-right num">{(r.winning?.n ?? 0) + (r.l1_offered?.n ?? 0)}</td></tr>)}</tbody>
          </table></div>
        </Card>
        <ChartCard title="Geographical demand" table={{ headers: ["State", "Tenders"], rows: p.states.map((s: any) => [s.state, s.count]) }}><IndiaTileMap data={p.states} /></ChartCard>
        <ChartCard title="Major buyers"><BarList items={p.top_buyers.map((b: any) => ({ label: b.buyer.name, value: b.count, slug: b.buyer.slug }))} valueFormat={(v) => `${count(v)} tenders`} href={(i) => `/buyers/${i.slug}`} /></ChartCard>
        <ChartCard title="Frequent suppliers (L1 winners)"><BarList items={p.frequent_suppliers.map((s: any) => ({ label: s.name, value: s.wins }))} valueFormat={(v) => `${count(v)} wins`} /></ChartCard>
      </div>
      {p.approved_makes.length > 0 && (
        <Card><CardHeader title="Brands named as approved makes" subtitle="How often each make is listed in matching BOQs" />
          <div className="flex flex-wrap gap-2 p-4">{p.approved_makes.map((m: any) => <Link key={m.brand} href={`/products?tab=brand&brand=${encodeURIComponent(m.brand)}`}><Badge tone="blue">{m.brand} · {m.count}</Badge></Link>)}</div>
        </Card>
      )}
      <div><h3 className="mb-2 font-semibold">Open opportunities</h3>{p.open_tenders.length ? <TenderRowsTable items={p.open_tenders} /> : <Empty title="No open tenders right now" />}</div>
    </div>
  );
}

function BrandView({ brand }: { brand: string }) {
  const { data: b, loading, error } = useApi<any>(brand ? `/api/brands?q=${encodeURIComponent(brand)}` : null);
  if (!brand) return <Empty title="Search a brand">See every tender that names your brand as an approved make — and where rivals are named instead.</Empty>;
  if (loading && !b) return <Skeleton className="h-40" />;
  if (error) return <ErrorBanner message={error} />;
  if (!b?.tenders) return <Empty title={`“${brand}” is not named in any tender BOQ we hold`} />;
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-3">
        <Kpi label="Tenders naming the brand" value={count(b.tenders)} />
        <Kpi label="Authorities" value={count(b.authorities)} />
        <Kpi label="Rival-only tenders" value={count(b.rival_only_tenders)} footnote="Tenders naming a co-listed rival but not this brand" />
      </div>
      <div className="grid gap-3 lg:grid-cols-2">
        <ChartCard title="Top authorities"><BarList items={b.top_authorities.map((a: any) => ({ label: a.buyer.name, value: a.count, slug: a.buyer.slug }))} valueFormat={(v) => `${count(v)} tenders`} href={(i) => `/buyers/${i.slug}`} /></ChartCard>
        <ChartCard title="Brands listed alongside"><BarList items={b.co_listed_brands.map((a: any) => ({ label: a.brand, value: a.count }))} valueFormat={(v) => `${count(v)} tenders`} /></ChartCard>
      </div>
      <Card><CardHeader title="Recent tenders naming the brand" />
        <div className="overflow-x-auto"><table className="w-full min-w-[700px] text-sm"><thead className="bg-muted/60 text-left text-xs uppercase text-muted-foreground"><tr><th className="px-4 py-2">Tender</th><th className="px-4 py-2">Buyer</th><th className="px-4 py-2">Published</th><th className="px-4 py-2">Winner (L1)</th></tr></thead>
          <tbody>{b.recent.map((t: any) => <tr key={t.id} className="border-t"><td className="max-w-[340px] px-4 py-2"><Link href={`/tenders/${t.id}`} className="line-clamp-1 hover:text-accent">{t.title}</Link></td><td className="px-4 py-2 text-[13px]">{t.buyer?.name}</td><td className="px-4 py-2 num">{date(t.published_date)}</td><td className="px-4 py-2 text-[13px]">{t.l1 ? <Link href={`/companies/${t.l1.bidder.id}`} className="hover:text-accent">{t.l1.bidder.name}</Link> : "—"}</td></tr>)}</tbody></table></div>
      </Card>
    </div>
  );
}

function Inner() {
  const sp = useSearchParams();
  const router = useRouter();
  const tab = sp.get("tab") || "product";
  const q = sp.get("q") || "";
  const brand = sp.get("brand") || "";
  return (
    <div className="page">
      <h1 className="h1">Manufacturer & product intelligence</h1>
      <p className="mt-1 text-sm text-muted-foreground">Government demand, price history, buyers and suppliers for any product — and where your brand is specified.</p>
      <Tabs value={tab} onValueChange={(v) => router.replace(`/products?tab=${v}&q=${encodeURIComponent(q)}&brand=${encodeURIComponent(brand)}`)} className="mt-4">
        <TabsList><TabsTrigger value="product">Product demand</TabsTrigger><TabsTrigger value="brand">Brand / approved makes</TabsTrigger></TabsList>
        <TabsContent value="product" className="pt-4">
          <div className="mb-4 max-w-3xl"><SearchBox initial={q} onSearch={(v) => router.replace(`/products?tab=product&q=${encodeURIComponent(v)}`)} placeholder="Product — e.g. laptop, solar module, DI pipe" /></div>
          <ProductView q={q} />
        </TabsContent>
        <TabsContent value="brand" className="pt-4">
          <div className="mb-4 max-w-3xl"><SearchBox initial={brand} onSearch={(v) => router.replace(`/products?tab=brand&brand=${encodeURIComponent(v)}`)} placeholder="Brand name" /></div>
          <BrandView brand={brand} />
        </TabsContent>
      </Tabs>
    </div>
  );
}

export default function ProductsPage() {
  return <Suspense><Inner /></Suspense>;
}
