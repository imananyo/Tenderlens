"use client";

import { Download, Info } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import * as React from "react";
import { Suspense } from "react";

import { BarList, ChartCard, Donut, IndiaTileMap, Kpi, SimpleBars, TrendChart, WinLossBar } from "@/components/charts";
import { SearchBox } from "@/components/search-box";
import { StatusBadge } from "@/components/tender";
import { Badge, Button, Card, CardHeader, Empty, ErrorBanner, Input, Select, Skeleton, cn, useToast } from "@/components/ui";
import { api, download, errorText } from "@/lib/api";
import { useRequireAuth } from "@/lib/auth";
import { count, date, inr, monthLabel } from "@/lib/format";

const WINDOWS = [["30d", "Last 30 days"], ["3m", "Last 3 months"], ["6m", "Last 6 months"], ["12m", "Last 12 months"], ["all", "All time"], ["custom", "Custom range"]];
const EXAMPLES = ["laptop", "CCTV camera", "road construction", "solar", "Ministry of Defence", "in Uttar Pradesh"];
const PROC_LABEL: Record<string, string> = { goods: "Goods", services: "Services", works: "Works", unknown: "Not stated" };
const TYPE_LABEL: Record<string, string> = { open: "Open bid", reverse_auction: "Reverse auction", eoi: "Expression of interest", limited: "Limited tender", unknown: "Not stated" };

function Section({ n, title, question, children }: { n: string; title: string; question: string; children: React.ReactNode }) {
  return (
    <section className="mt-8">
      <div className="mb-3 flex items-baseline gap-3">
        <span className="text-sm font-semibold text-accent num">{n}</span>
        <div><div className="label">{title}</div><h2 className="text-lg font-semibold">{question}</h2></div>
      </div>
      {children}
    </section>
  );
}

function ago(iso?: string | null) {
  if (!iso) return "never";
  const mins = Math.round((Date.now() - new Date(iso + (iso.endsWith("Z") ? "" : "Z")).getTime()) / 60000);
  if (mins < 60) return `${Math.max(mins, 0)} min ago`;
  if (mins < 48 * 60) return `${Math.round(mins / 60)} h ago`;
  return `${Math.round(mins / 1440)} days ago`;
}

function AnalyticsInner() {
  const user = useRequireAuth();
  const sp = useSearchParams();
  const router = useRouter();
  const toast = useToast();
  const q = sp.get("q") || "";
  const [win, setWin] = React.useState(sp.get("window") || "6m");
  const [from, setFrom] = React.useState("");
  const [to, setTo] = React.useState("");
  const [feedStatus, setFeedStatus] = React.useState("active");
  const [feedLimit, setFeedLimit] = React.useState(50);
  const [data, setData] = React.useState<any>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [loading, setLoading] = React.useState(false);

  const body = React.useMemo(() => ({ q, window: win === "custom" ? "all" : win, date_from: win === "custom" && from ? from : null, date_to: win === "custom" && to ? to : null, feed_status: feedStatus || null, feed_limit: feedLimit }), [q, win, from, to, feedStatus, feedLimit]);
  React.useEffect(() => {
    if (!user) return;
    if (win === "custom" && !from && !to) return;
    setLoading(true);
    setError(null);
    api("/api/analytics", { body }).then(setData).catch((e) => setError(errorText(e))).finally(() => setLoading(false));
  }, [user, body, win, from, to]);

  if (!user) return null;
  const m = data?.market;
  const b = data?.buyers;
  const bd = data?.bidders;
  const hasValues = !!m?.has_values;
  const hasL1 = !!data?.feed?.some((t: any) => t.l1);
  const search = (extra: string) => `/tenders?q=${encodeURIComponent(`${q} ${extra}`.trim())}`;

  return (
    <div className="page">
      <h1 className="h1">Tender analytics</h1>
      <p className="mt-1 text-sm text-muted-foreground">What is being bought, by whom, where, and how much time you have to bid — from live government sources.</p>
      <div className="mt-4 flex flex-col gap-3 lg:flex-row lg:items-center">
        <div className="flex-1"><SearchBox initial={q} onSearch={(v) => router.replace(`/analytics?q=${encodeURIComponent(v)}&window=${win}`)} placeholder="Product, keyword, organisation or state — e.g. laptop, CCTV in Bihar" /></div>
        <Select value={win} onChange={(e) => setWin(e.target.value)} aria-label="Date range">{WINDOWS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Select>
        {win === "custom" && (
          <div className="flex gap-2"><Input type="date" value={from} onChange={(e) => setFrom(e.target.value)} aria-label="From" /><Input type="date" value={to} onChange={(e) => setTo(e.target.value)} aria-label="To" /></div>
        )}
        <Button variant="outline" disabled={!data} onClick={() => download("/api/analytics/export", body, "analytics.xlsx").then(() => toast("Report downloaded")).catch((e) => toast(errorText(e), "error"))}><Download className="h-4 w-4" /> Excel report</Button>
      </div>
      {!q && <div className="mt-3 flex flex-wrap gap-1.5 text-[13px]"><span className="text-muted-foreground">Try:</span>{EXAMPLES.map((e) => <button key={e} className="rounded-full border bg-card px-2.5 py-0.5 hover:border-accent" onClick={() => router.replace(`/analytics?q=${encodeURIComponent(e)}`)}>{e}</button>)}</div>}

      {error && <div className="mt-4"><ErrorBanner message={error} /></div>}
      {loading && !data && <div className="mt-6 grid gap-3 md:grid-cols-4">{Array.from({ length: 8 }).map((_, i) => <Skeleton key={i} className="h-24" />)}</div>}
      {data && (
        <div className={cn(loading && "opacity-60 transition-opacity")}>
          <div className="mt-4 flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
            Showing <span className="font-medium text-foreground">{data.query}</span>
            {b.portals.map((p: any) => <Badge key={p.code} tone="blue" title={`Last successful update ${ago(p.last_success_at)}`}>{p.name.replace(/\s*\(.+\)/, "")}: {count(p.count)}</Badge>)}
          </div>
          {data.insights.values && (
            <div className="mt-3 flex items-start gap-2 rounded-lg border bg-muted/40 px-3 py-2 text-[13px] text-muted-foreground"><Info className="mt-0.5 h-4 w-4 shrink-0" />{data.insights.values}</div>
          )}

          <Section n="01" title="Market activity" question="How much is out there right now?">
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
              <Kpi label="Tenders" value={count(m.tenders)} sub={hasValues ? `${inr(m.total_value)} where published` : `in ${WINDOWS.find(([k]) => k === win)?.[1]?.toLowerCase() || "selection"}`} />
              <Kpi label="Open for bids" value={count(m.active.count)} sub={m.tenders ? `${Math.round((m.active.count / m.tenders) * 100)}% of all` : undefined} />
              <Kpi label="Closing in 7 days" value={count(m.closing_soon)} sub={<Link className="text-accent" href={search("closing in 7 days")}>View tenders →</Link>} />
              <Kpi label="Buying organisations" value={count(b.organisation_count)} sub={b.ministries.length ? `under ${count(b.ministries.length)}+ ministries` : undefined} />
              <Kpi label="Typical bid window" value={m.bid_window_days ? `${m.bid_window_days.median} days` : "—"} sub={m.bid_window_days ? `median · average ${m.bid_window_days.average} days` : "no dates published"} />
            </div>
            <div className="mt-3 grid gap-3 lg:grid-cols-2">
              <ChartCard title="When do open tenders close?" insight={data.insights.market}
                table={{ headers: ["Closes in", "Open tenders"], rows: b.closing.buckets.map((x: any) => [x.label, x.count]) }}>
                <SimpleBars data={b.closing.buckets} xKey="label" yKey="count" label="Open tenders" />
              </ChartCard>
              <ChartCard title="Tenders published per day (last 30 days)" insight="New tenders by publication date. Spikes usually follow a source being added or a backlog being published."
                table={{ headers: ["Day", "Tenders"], rows: b.daily.map((x: any) => [x.label, x.count]) }}>
                <SimpleBars data={b.daily.map((x: any) => ({ ...x, label: x.label.split(" ")[0] }))} xKey="label" yKey="count" label="Tenders published" />
              </ChartCard>
            </div>
            <div className="mt-3 grid gap-3 lg:grid-cols-3">
              <ChartCard title="Status" table={{ headers: ["Stage", "Tenders"], rows: [["Open", m.active.count], ["Under evaluation", m.under_evaluation.count], ["Awarded", m.awarded.count], ["Closed", m.closed.count], ["Cancelled", m.cancelled.count]] }}>
                <Donut centerLabel="tenders" items={[{ label: "Open", value: m.active.count }, { label: "Under evaluation", value: m.under_evaluation.count }, { label: "Awarded", value: m.awarded.count }, { label: "Closed", value: m.closed.count }, { label: "Cancelled", value: m.cancelled.count }].filter((x) => x.value)} />
              </ChartCard>
              <ChartCard title="Goods, services or works" table={{ headers: ["Type", "Tenders"], rows: b.procurement_types.map((x: any) => [PROC_LABEL[x.key] || x.key, x.count]) }}>
                <Donut centerLabel="tenders" items={b.procurement_types.map((x: any) => ({ label: PROC_LABEL[x.key] || x.key, value: x.count }))} />
              </ChartCard>
              <ChartCard title="Bid or reverse auction" insight="On GeM, a reverse auction (RA) follows a bid: qualified sellers re-quote prices downward." table={{ headers: ["Tender type", "Tenders"], rows: b.tender_types.map((x: any) => [TYPE_LABEL[x.key] || x.key, x.count]) }}>
                <Donut centerLabel="tenders" items={b.tender_types.map((x: any) => ({ label: TYPE_LABEL[x.key] || x.key, value: x.count }))} />
              </ChartCard>
            </div>
            {hasValues && b.monthly.some((x: any) => x.value) && (
              <div className="mt-3"><ChartCard title="Monthly procurement" insight="Tenders published per month (value only where the source publishes it)." table={{ headers: ["Month", "Tenders", "Value"], rows: b.monthly.map((x: any) => [monthLabel(x.month), x.count, inr(x.value)]) }}><TrendChart data={b.monthly} /></ChartCard></div>
            )}
          </Section>

          <Section n="02" title="Buyer intelligence" question="Who is buying, and where?">
            <div className="grid gap-3 lg:grid-cols-3">
              <ChartCard title="Most active buying organisations" insight={data.insights.buyers} table={{ headers: ["Organisation", "Tenders", ...(hasValues ? ["Value"] : [])], rows: b.organisations.map((o: any) => [o.name, o.count, ...(hasValues ? [inr(o.value)] : [])]) }}>
                <BarList items={b.organisations.map((o: any) => ({ label: o.name, value: o.count, key: o.id, slug: o.slug }))} valueFormat={count} href={(i) => `/buyers/${i.slug}`} />
              </ChartCard>
              <ChartCard title="Top ministries" insight={data.insights.ministries} table={{ headers: ["Ministry", "Tenders", "Buying offices"], rows: b.ministries.map((x: any) => [x.name, x.count, x.buyers]) }}>
                <BarList items={b.ministries.map((x: any) => ({ label: x.name, value: x.count, sub: `${x.buyers} offices` }))} valueFormat={count} secondary={(i) => i.sub} href={(i) => search(i.label)} />
              </ChartCard>
              <ChartCard title="State-wise demand"
                insight={b.states[0] ? `${b.states[0].state} leads with ${count(b.states[0].count)} tenders. State is known for ${b.state_coverage}% of tenders — central buyers on GeM often don't state one.` : `State is known for ${b.state_coverage}% of tenders.`}
                table={{ headers: ["State", "Tenders"], rows: b.states.map((s: any) => [s.state, s.count]) }}>
                <IndiaTileMap data={b.states} metric="count" onSelect={(s) => router.push(search(`in ${s}`))} />
              </ChartCard>
            </div>
            <div className="mt-3 grid gap-3 lg:grid-cols-2">
              <ChartCard title="What is being bought" insight="Most frequent item categories in this selection." table={{ headers: ["Category", "Tenders"], rows: b.categories.map((c: any) => [c.name, c.count]) }}>
                <BarList items={b.categories.map((c: any) => ({ label: c.name, value: c.count }))} valueFormat={count} href={(i) => search(i.label)} />
              </ChartCard>
              <ChartCard title="Sources" insight="Every figure on this page comes from these official sources." table={{ headers: ["Source", "Tenders", "Open", "Last updated"], rows: b.portals.map((p: any) => [p.name, p.count, p.active, ago(p.last_success_at)]) }}>
                <ul className="divide-y text-sm">
                  {b.portals.map((p: any) => (
                    <li key={p.code} className="flex items-center justify-between gap-3 py-2">
                      <div><div className="font-medium">{p.name}</div><div className="text-xs text-muted-foreground">Updated {ago(p.last_success_at)}</div></div>
                      <div className="text-right num"><div>{count(p.count)}</div><div className="text-xs text-muted-foreground">{count(p.active)} open</div></div>
                    </li>
                  ))}
                </ul>
              </ChartCard>
            </div>
          </Section>

          <Section n="03" title="Bidder intelligence" question="Who will you be up against?">
            {bd.top_winners.length ? (
              <Card>
                <CardHeader title="Top bidders by value won" subtitle={data.insights.bidders} />
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[760px] text-sm">
                    <thead className="bg-muted/60 text-left text-xs uppercase tracking-wide text-muted-foreground"><tr><th className="px-4 py-2">Bidder</th><th className="px-4 py-2 text-right">Value won</th><th className="px-4 py-2 text-right">Bids</th><th className="px-4 py-2">Won · lost · pending</th><th className="px-4 py-2 text-right">Win rate</th><th className="px-4 py-2 text-right">Avg winning price</th></tr></thead>
                    <tbody>{bd.top_winners.map((x: any) => (
                      <tr key={x.id} className="border-t">
                        <td className="px-4 py-2"><Link href={`/companies/${x.id}`} className="font-medium hover:text-accent">{x.name}</Link></td>
                        <td className="px-4 py-2 text-right num">{inr(x.value_won, { fallback: "—" })}</td>
                        <td className="px-4 py-2 text-right num">{x.participated}</td>
                        <td className="px-4 py-2"><WinLossBar won={x.won} lost={x.lost} pending={x.pending + x.tech_rejected} /></td>
                        <td className="px-4 py-2 text-right num">{x.win_rate.value != null ? `${x.win_rate.value}%` : <span className="text-xs text-muted-foreground" title={x.win_rate.note}>n/a ({x.win_rate.decided} decided)</span>}</td>
                        <td className="px-4 py-2 text-right num">{inr(x.avg_winning_price, { fallback: "—" })}</td>
                      </tr>
                    ))}</tbody>
                  </table>
                </div>
                <p className="border-t px-4 py-2 text-xs text-muted-foreground">Win rate is shown only with ≥5 decided bids covering ≥60% of participations. {count(bd.tenders_with_bid_data)} tenders in this selection have bid data.</p>
              </Card>
            ) : (
              <Empty title="No bid results for this selection yet">
                GeM results (sellers, offered prices, L1 and awards) are collected every 3 hours for recently closed bids. Try a wider date range or a different search.
              </Empty>
            )}
          </Section>

          <Section n="04" title="Tender feed" question="What should you look at first?">
            <Card>
              <div className="flex flex-wrap items-center gap-2 border-b px-4 py-2.5">
                {[["active", `Open (${count(m.active.count)})`], ["", "All"], ["closed", `Closed (${count(m.closed.count)})`], ...(m.cancelled.count ? [["cancelled", `Cancelled (${count(m.cancelled.count)})`]] : []), ...(m.under_evaluation.count ? [["under_evaluation", `Under evaluation (${count(m.under_evaluation.count)})`]] : []), ...(m.awarded.count ? [["awarded", `Awarded (${count(m.awarded.count)})`]] : [])].map(([k, l]) => (
                  <button key={k} onClick={() => { setFeedStatus(k); setFeedLimit(50); }} className={cn("rounded-full border px-2.5 py-0.5 text-xs", feedStatus === k ? "border-accent bg-blue-50 text-accent dark:bg-blue-950" : "hover:bg-muted")}>{l}</button>
                ))}
                <Link href={`/tenders?q=${encodeURIComponent(q)}&all=1`} className="ml-auto text-xs text-accent">Open in search →</Link>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full min-w-[820px] text-sm">
                  <thead className="text-left text-xs uppercase tracking-wide text-muted-foreground"><tr><th className="px-4 py-2">Tender</th><th className="px-4 py-2">Buyer</th><th className="px-4 py-2">Status</th><th className="px-4 py-2">Closes</th><th className="px-4 py-2">Source</th>{hasValues && <th className="px-4 py-2 text-right">Estimate</th>}{hasL1 && <th className="px-4 py-2 text-right">L1 price</th>}{hasL1 && <th className="px-4 py-2">L1 / winner</th>}</tr></thead>
                  <tbody>{data.feed.map((t: any) => (
                    <tr key={t.id} className="border-t align-top">
                      <td className="max-w-[360px] px-4 py-2"><Link href={`/tenders/${t.id}`} className="line-clamp-2 hover:text-accent">{t.title}</Link><div className="text-xs text-muted-foreground">{[t.reference_number || t.source_tender_id, t.state].filter(Boolean).join(" · ")}</div></td>
                      <td className="max-w-[220px] px-4 py-2 text-[13px]">{t.buyer?.name || "—"}</td>
                      <td className="px-4 py-2"><StatusBadge status={t.status} /></td>
                      <td className="whitespace-nowrap px-4 py-2 text-[13px] num">{date(t.closing_date)}</td>
                      <td className="px-4 py-2 text-[13px]">{t.source_url ? <a href={t.source_url} target="_blank" rel="noreferrer" className="text-accent hover:underline">{(t.portal?.name || "Official source").replace(/\s*\(.+\)/, "")}</a> : (t.portal?.name || "—")}</td>
                      {hasValues && <td className="px-4 py-2 text-right num">{inr(t.estimated_value, { fallback: "—" })}</td>}
                      {hasL1 && <td className="px-4 py-2 text-right font-medium num">{inr(t.l1?.price, { compact: false, fallback: "—" })}</td>}
                      {hasL1 && <td className="px-4 py-2 text-[13px]">{t.l1 ? <><Link href={`/companies/${t.l1.bidder.id}`} className="hover:text-accent">{t.l1.bidder.name}</Link>{t.l1.won && <Badge tone="green" className="ml-1.5">Won</Badge>}</> : "—"}</td>}
                    </tr>
                  ))}</tbody>
                </table>
                {!data.feed.length && <p className="px-4 py-6 text-center text-sm text-muted-foreground">No tenders in this stage.</p>}
                {data.feed.length >= feedLimit && feedLimit < 1000 && (
                  <div className="border-t p-3 text-center"><Button variant="outline" size="sm" onClick={() => setFeedLimit((n) => Math.min(n + 100, 1000))} loading={loading}>Show {feedLimit < 900 ? 100 : 1000 - feedLimit} more</Button></div>
                )}
              </div>
            </Card>
          </Section>
        </div>
      )}
    </div>
  );
}

export default function AnalyticsPage() {
  return <Suspense><AnalyticsInner /></Suspense>;
}
