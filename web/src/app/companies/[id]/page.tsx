"use client";

import { Swords } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import * as React from "react";

import { BarList, ChartCard, Donut, Kpi, SimpleBars, StackedBars } from "@/components/charts";
import { StatusBadge, TenderRowsTable } from "@/components/tender";
import { Badge, Button, Card, CardHeader, Dialog, Empty, ErrorBanner, Input, Select, Skeleton, Tabs, TabsContent, TabsList, TabsTrigger, useToast } from "@/components/ui";
import { api, errorText } from "@/lib/api";
import { useRequireAuth } from "@/lib/auth";
import { count, date, inr } from "@/lib/format";
import { useApi } from "@/lib/use-api";

export default function CompanyProfile() {
  const user = useRequireAuth();
  const { id } = useParams<{ id: string }>();
  const toast = useToast();
  const [win, setWin] = React.useState("all");
  const { data: p, error, loading, reload } = useApi<any>(user ? `/api/companies/${id}?window=${win}` : null, [user?.id]);
  const [h2h, setH2h] = React.useState<any>(null);
  const [aliasOpen, setAliasOpen] = React.useState(false);
  const [alias, setAlias] = React.useState("");

  const openH2H = async (otherId: number) => {
    try { setH2h(await api(`/api/companies/${id}/vs/${otherId}`)); } catch (e) { toast(errorText(e), "error"); }
  };
  const addAlias = async () => {
    try { await api(`/api/companies/${id}/aliases`, { body: { alias } }); toast("Spelling added — future results will be merged"); setAliasOpen(false); reload(); }
    catch (e) { toast(errorText(e), "error"); }
  };

  if (!user) return null;
  if (loading && !p) return <div className="page space-y-3"><Skeleton className="h-8 w-1/2" /><div className="grid gap-3 md:grid-cols-4">{Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-24" />)}</div></div>;
  if (error) return <div className="page"><ErrorBanner message={error} onRetry={reload} /></div>;
  if (!p) return null;
  const k = p.kpis;
  const wr = k.win_rate;

  return (
    <div className="page">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2"><h1 className="h1">{p.company.name}</h1>{p.company.data_origin === "synthetic" && <Badge tone="violet">Demo company</Badge>}{p.company.is_msme && <Badge tone="slate">MSME</Badge>}</div>
          <p className="mt-1 text-sm text-muted-foreground">{[p.company.business_category, p.company.state, p.company.gstin && `GSTIN ${p.company.gstin}`].filter(Boolean).join(" · ")} · {count(k.participated)} bids on record</p>
          {p.aliases?.length > 0 && <p className="mt-1 text-xs text-muted-foreground">Also known as: {p.aliases.join(", ")}</p>}
        </div>
        <div className="flex gap-2">
          <Select value={win} onChange={(e) => setWin(e.target.value)} aria-label="Period"><option value="all">All time</option><option value="12m">Last 12 months</option><option value="24m">Last 24 months</option></Select>
          <Button variant="outline" onClick={() => setAliasOpen(true)}>Add a spelling</Button>
        </div>
      </div>

      <div className="mt-5 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Kpi label="Bids on record" value={count(k.participated)} sub={`${inr(k.bid_value, { fallback: "—" })} quoted`} />
        <Kpi label="Won" value={count(k.won)} sub={`${count(k.lost)} lost · ${count(k.pending)} pending · ${count(k.tech_rejected)} tech-rejected`} />
        <Kpi label="Awarded value" value={inr(k.awarded_value, { fallback: "₹0" })} sub={k.avg_contract_value ? `avg ${inr(k.avg_contract_value)} per contract` : undefined} footnote={k.conversion_by_value != null ? `${k.conversion_by_value}% of quoted value converted` : undefined} />
        <Kpi label="Win rate" value={wr.value != null ? `${wr.value}%` : "Not enough data"} tone={wr.value == null ? "muted" : "default"} sub={`${wr.decided} decided of ${wr.participated} bids`} footnote={`Outcome coverage ${wr.coverage}%${wr.note ? ` — ${wr.note}` : ""}`} />
      </div>

      <Tabs defaultValue="overview" className="mt-6">
        <TabsList>
          <TabsTrigger value="overview">Overview</TabsTrigger>
          <TabsTrigger value="buyers">Organisations</TabsTrigger>
          <TabsTrigger value="rivals">Competitors</TabsTrigger>
          <TabsTrigger value="pricing">L1 pricing</TabsTrigger>
          <TabsTrigger value="history">Bid history</TabsTrigger>
          <TabsTrigger value="missed">Missed opportunities</TabsTrigger>
        </TabsList>
        <TabsContent value="overview" className="grid gap-3 pt-4 lg:grid-cols-2">
          <ChartCard title="Bid outcomes" insight="Share of all bids by outcome." table={{ headers: ["Outcome", "Bids"], rows: [["Won", k.won], ["Lost", k.lost], ["Pending", k.pending], ["Tech rejected", k.tech_rejected]] }}>
            <Donut items={[{ label: "Won", value: k.won }, { label: "Lost", value: k.lost }, { label: "Pending", value: k.pending }, { label: "Tech rejected", value: k.tech_rejected }]} centerLabel="bids" />
          </ChartCard>
          <ChartCard title="Yearly bidding trend" table={{ headers: ["Year", "Bids", "Won", "Lost", "Value won"], rows: p.yearly.map((y: any) => [y.year, y.participated, y.won, y.lost, inr(y.value_won)]) }}>
            <StackedBars data={p.yearly.map((y: any) => ({ year: y.year, won: y.won, lost: y.lost, other: y.participated - y.won - y.lost }))} xKey="year"
              series={[{ key: "won", label: "Won" }, { key: "lost", label: "Lost" }, { key: "other", label: "Pending / rejected" }]} />
          </ChartCard>
          <ChartCard title="Tender value distribution" insight="Bids by tender size." table={{ headers: ["Bucket", "Bids", "Won"], rows: p.value_distribution.map((b: any) => [b.bucket, b.participated, b.won]) }}>
            <SimpleBars data={p.value_distribution} xKey="bucket" yKey="participated" label="Bids" />
          </ChartCard>
          <ChartCard title="Operating states" table={{ headers: ["State", "Bids", "Won", "Value won"], rows: p.states.map((s: any) => [s.state, s.participated, s.won, inr(s.value_won)]) }}>
            <BarList items={p.states.map((s: any) => ({ label: s.state, value: s.participated, sub: `${s.won} won` }))} valueFormat={(v) => `${count(v)} bids`} secondary={(i) => i.sub} max={8} />
          </ChartCard>
        </TabsContent>
        <TabsContent value="buyers" className="pt-4">
          <Card>
            <CardHeader title="Government buyers" subtitle="Organisations this company bids with, by value won" />
            <div className="overflow-x-auto"><table className="w-full min-w-[600px] text-sm">
              <thead className="bg-muted/60 text-left text-xs uppercase text-muted-foreground"><tr><th className="px-4 py-2">Organisation</th><th className="px-4 py-2 text-right">Bids</th><th className="px-4 py-2 text-right">Won</th><th className="px-4 py-2 text-right">Value won</th></tr></thead>
              <tbody>{p.top_buyers.map((b: any) => <tr key={b.buyer.id} className="border-t"><td className="px-4 py-2"><Link className="hover:text-accent" href={`/buyers/${b.buyer.slug}`}>{b.buyer.name}</Link></td><td className="px-4 py-2 text-right num">{b.participated}</td><td className="px-4 py-2 text-right num">{b.won}</td><td className="px-4 py-2 text-right num">{inr(b.value_won, { fallback: "—" })}</td></tr>)}</tbody>
            </table></div>
          </Card>
        </TabsContent>
        <TabsContent value="rivals" className="pt-4">
          <Card>
            <CardHeader title="Head-to-head rivals" subtitle="Companies that bid on the same tenders" />
            {p.competitors.length ? <div className="overflow-x-auto"><table className="w-full min-w-[680px] text-sm">
              <thead className="bg-muted/60 text-left text-xs uppercase text-muted-foreground"><tr><th className="px-4 py-2">Rival</th><th className="px-4 py-2 text-right">Met in</th><th className="px-4 py-2 text-right">They won</th><th className="px-4 py-2 text-right">You won</th><th className="px-4 py-2">Ranked higher (you · them)</th><th /></tr></thead>
              <tbody>{p.competitors.map((c: any) => (
                <tr key={c.bidder.id} className="border-t"><td className="px-4 py-2"><Link href={`/companies/${c.bidder.id}`} className="font-medium hover:text-accent">{c.bidder.name}</Link></td>
                  <td className="px-4 py-2 text-right num">{c.encounters}</td><td className="px-4 py-2 text-right num">{c.they_won}</td><td className="px-4 py-2 text-right num">{c.you_won}</td>
                  <td className="px-4 py-2 num">{c.you_ranked_higher} · {c.they_ranked_higher}</td>
                  <td className="px-4 py-2 text-right"><Button size="sm" variant="ghost" onClick={() => openH2H(c.bidder.id)}><Swords className="h-4 w-4" /> Compare</Button></td></tr>
              ))}</tbody>
            </table></div> : <div className="p-4"><Empty title="No shared tenders found" /></div>}
          </Card>
        </TabsContent>
        <TabsContent value="pricing" className="pt-4">
          <Card>
            <CardHeader title="Historical L1 (winning) prices" subtitle="Price relative to the published estimate" />
            {p.l1_history.length ? <div className="overflow-x-auto"><table className="w-full min-w-[700px] text-sm">
              <thead className="bg-muted/60 text-left text-xs uppercase text-muted-foreground"><tr><th className="px-4 py-2">Tender</th><th className="px-4 py-2">Date</th><th className="px-4 py-2 text-right">Estimate</th><th className="px-4 py-2 text-right">L1 price</th><th className="px-4 py-2 text-right">vs estimate</th></tr></thead>
              <tbody>{p.l1_history.map((r: any) => <tr key={r.tender.id} className="border-t"><td className="max-w-[360px] px-4 py-2"><Link href={`/tenders/${r.tender.id}`} className="line-clamp-1 hover:text-accent">{r.tender.title}</Link></td><td className="px-4 py-2 num">{date(r.date)}</td><td className="px-4 py-2 text-right num">{inr(r.estimate)}</td><td className="px-4 py-2 text-right font-medium num">{inr(r.price)}</td><td className="px-4 py-2 text-right num">{r.pct_vs_estimate != null ? `${r.pct_vs_estimate > 0 ? "+" : ""}${r.pct_vs_estimate}%` : "—"}</td></tr>)}</tbody>
            </table></div> : <div className="p-4"><Empty title="No winning prices on record" /></div>}
          </Card>
        </TabsContent>
        <TabsContent value="history" className="pt-4">
          <Card><div className="overflow-x-auto"><table className="w-full min-w-[760px] text-sm">
            <thead className="bg-muted/60 text-left text-xs uppercase text-muted-foreground"><tr><th className="px-4 py-2">Tender</th><th className="px-4 py-2">Status</th><th className="px-4 py-2 text-right">Quoted</th><th className="px-4 py-2">Rank</th><th className="px-4 py-2">Outcome</th></tr></thead>
            <tbody>{p.history.map((h: any) => <tr key={h.tender.id} className="border-t align-top"><td className="max-w-[420px] px-4 py-2"><Link href={`/tenders/${h.tender.id}`} className="line-clamp-2 hover:text-accent">{h.tender.title}</Link><div className="text-xs text-muted-foreground">{h.tender.buyer?.name} · {date(h.tender.published_date)}</div></td>
              <td className="px-4 py-2"><StatusBadge status={h.tender.status} /></td><td className="px-4 py-2 text-right num">{inr(h.quoted_price, { fallback: "—" })}</td><td className="px-4 py-2">{h.rank ? `L${h.rank}` : "—"}</td>
              <td className="px-4 py-2 capitalize">{h.outcome.replace("_", " ")}{h.rejection_reason && <div className="text-xs text-muted-foreground">{h.rejection_reason}</div>}</td></tr>)}</tbody>
          </table></div></Card>
        </TabsContent>
        <TabsContent value="missed" className="pt-4">
          <p className="mb-3 text-sm text-muted-foreground">Open tenders in this company's main categories and states that they have not bid on (yet).</p>
          {p.missed_opportunities.length ? <TenderRowsTable items={p.missed_opportunities} /> : <Empty title="No matching open tenders" />}
        </TabsContent>
      </Tabs>

      <Dialog open={!!h2h} onOpenChange={(o) => !o && setH2h(null)} title="Head-to-head" wide description={h2h ? `${h2h.a.name} vs ${h2h.b.name} — met in ${h2h.encounters} tenders` : ""}>
        {h2h && (
          <div>
            <div className="grid grid-cols-3 gap-3 text-center">
              <Card className="p-3"><div className="label">{h2h.a.name.split(" ")[0]} wins</div><div className="text-xl font-semibold num">{h2h.a_wins}</div></Card>
              <Card className="p-3"><div className="label">{h2h.b.name.split(" ")[0]} wins</div><div className="text-xl font-semibold num">{h2h.b_wins}</div></Card>
              <Card className="p-3"><div className="label">{h2h.a.name.split(" ")[0]} priced lower</div><div className="text-xl font-semibold num">{h2h.a_priced_lower}</div></Card>
            </div>
            <table className="mt-4 w-full text-sm"><thead className="text-left text-xs text-muted-foreground"><tr><th className="py-1">Tender</th><th className="py-1 text-right">{h2h.a.name.split(" ")[0]}</th><th className="py-1 text-right">{h2h.b.name.split(" ")[0]}</th></tr></thead>
              <tbody>{h2h.tenders.map((r: any) => <tr key={r.tender.id} className="border-t"><td className="max-w-[300px] py-1.5"><Link href={`/tenders/${r.tender.id}`} className="line-clamp-1 hover:text-accent">{r.tender.title}</Link></td><td className="py-1.5 text-right num">{r.a.rank ? `L${r.a.rank}` : "—"} · {inr(r.a.price, { fallback: "—" })}</td><td className="py-1.5 text-right num">{r.b.rank ? `L${r.b.rank}` : "—"} · {inr(r.b.price, { fallback: "—" })}</td></tr>)}</tbody></table>
          </div>
        )}
      </Dialog>
      <Dialog open={aliasOpen} onOpenChange={setAliasOpen} title="Add another spelling" description="Bid results often spell company names differently. Adding a spelling merges future results into this profile.">
        <Input value={alias} onChange={(e) => setAlias(e.target.value)} placeholder="e.g. M/s Sahyadri Infracon Pvt. Ltd." />
        <div className="mt-4 flex justify-end gap-2"><Button variant="outline" onClick={() => setAliasOpen(false)}>Cancel</Button><Button onClick={addAlias} disabled={alias.length < 2}>Add</Button></div>
      </Dialog>
    </div>
  );
}

