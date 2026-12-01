"use client";

import { ArrowLeft, Download, ExternalLink, FileText, Sparkles, Trophy } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import * as React from "react";

import { ClosingChip, OriginBadge, SaveButton, StatusBadge } from "@/components/tender";
import { Badge, Button, Card, CardBody, CardHeader, Empty, ErrorBanner, Skeleton, Tabs, TabsContent, TabsList, TabsTrigger, Textarea, cn, useToast } from "@/components/ui";
import { api, download, errorText } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { date, inr, money, pct } from "@/lib/format";
import { useApi } from "@/lib/use-api";

function Fact({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex justify-between gap-4 border-b py-2 text-sm last:border-b-0">
      <span className="text-muted-foreground">{label}</span>
      <span className="text-right font-medium num">{children ?? "—"}</span>
    </div>
  );
}

function Notes({ tenderId, saved }: { tenderId: number; saved: any }) {
  const toast = useToast();
  const [notes, setNotes] = React.useState(saved?.notes || "");
  const [stage, setStage] = React.useState(saved?.pipeline_stage || "interested");
  const save = async () => {
    try { await api(`/api/tenders/${tenderId}/save`, { method: "PUT", body: { notes, pipeline_stage: stage } }); toast("Notes saved"); }
    catch (e) { toast(errorText(e), "error"); }
  };
  return (
    <Card>
      <CardHeader title="My notes & bid stage" />
      <CardBody className="space-y-2">
        <select value={stage} onChange={(e) => setStage(e.target.value)} className="h-9 w-full rounded-md border bg-card px-2 text-sm" aria-label="Bid stage">
          {["interested", "preparing", "submitted", "won", "lost"].map((s) => <option key={s} value={s} className="capitalize">{s[0].toUpperCase() + s.slice(1)}</option>)}
        </select>
        <Textarea value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Pre-bid queries, partner ideas, document status…" />
        <Button size="sm" onClick={save}>Save notes</Button>
      </CardBody>
    </Card>
  );
}

export default function TenderDetail() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const { user } = useAuth();
  const toast = useToast();
  const { data: t, error, loading, reload } = useApi<any>(`/api/tenders/${id}`, [user?.id]);
  const { data: comp } = useApi<any>(t?.result ? `/api/tenders/${id}/boq-comparison` : null, [t?.id]);
  const [fetching, setFetching] = React.useState(false);
  const analyseGem = async () => {
    if (!user) { router.push(`/login?next=/tenders/${id}`); return; }
    setFetching(true);
    try {
      const r = await api<any>(`/api/documents/from-tender/${id}`, { method: "POST" });
      toast(`Downloaded ${r.downloaded.length} document(s) from GeM${r.manual.length ? ` · ${r.manual.length} must be downloaded manually` : ""}`);
      router.push(`/analysis/${r.id}`);
    } catch (e) { toast(errorText(e), "error"); } finally { setFetching(false); }
  };

  if (loading && !t) return <div className="page space-y-3"><Skeleton className="h-8 w-2/3" /><Skeleton className="h-40 w-full" /><Skeleton className="h-64 w-full" /></div>;
  if (error) return <div className="page"><ErrorBanner message={error} onRetry={reload} /></div>;
  if (!t) return null;
  const res = t.result;
  const fmtMoney = (v: number | null) => (t.currency === "INR" ? inr(v) : money(v, t.currency));

  return (
    <div className="page">
      <button onClick={() => router.back()} className="mb-3 inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground"><ArrowLeft className="h-4 w-4" /> Back</button>
      {t.data_origin === "synthetic" && (
        <div className="mb-4 rounded-md border border-violet-200 bg-violet-50 px-4 py-2.5 text-sm text-violet-800 dark:border-violet-900 dark:bg-violet-950 dark:text-violet-200">
          This is a <strong>fictional demonstration record</strong>. It is not a live government opportunity and its source link does not exist.
        </div>
      )}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0 max-w-4xl">
          <div className="flex flex-wrap items-center gap-1.5">
            <StatusBadge status={t.status} /><OriginBadge origin={t.data_origin} />
            {t.portal && <Badge>{t.portal.name}</Badge>}{t.category && <Badge tone="slate">{t.category}</Badge>}
            <Badge tone="slate" className="capitalize">{t.procurement_type}</Badge>
          </div>
          <h1 className="mt-2 text-xl font-semibold leading-snug md:text-2xl">{t.title}</h1>
          <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-sm text-muted-foreground">
            {t.buyer && <Link href={`/buyers/${t.buyer.slug}`} className="font-medium text-foreground hover:text-accent">{t.buyer.name}</Link>}
            {t.department && <span>{t.department}</span>}
            <span>{[t.city, t.state || t.country].filter(Boolean).join(", ")}</span>
            <span className="num">{t.public_id} · Source ID {t.source_tender_id}</span>
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          {/bidplus\.gem\.gov\.in\/show(bid|ra|directra)Document/i.test(t.source_url || "")
            ? <Button variant="accent" onClick={analyseGem} loading={fetching} title="Downloads the public bid PDF and its attachments from GeM and analyses them"><Sparkles className="h-4 w-4" /> Analyse bid documents</Button>
            : <Button asChild variant="accent"><Link href={`/analysis?tender_id=${t.id}`}><Sparkles className="h-4 w-4" /> Analyse documents</Link></Button>}
          {t.source_url && t.data_origin !== "synthetic" && <Button asChild variant="outline"><a href={t.source_url} target="_blank" rel="noreferrer"><ExternalLink className="h-4 w-4" /> Official source</a></Button>}
          <SaveButton tender={{ ...t, saved: !!t.saved && !t.saved.is_rejected }} />
        </div>
      </div>

      <div className="mt-4 grid grid-cols-2 gap-3 md:grid-cols-5">
        {[["Estimated value", fmtMoney(t.estimated_value)], ["EMD", t.emd ? inr(t.emd) : t.emd === 0 ? "Not required" : "Refer docs"], ["Tender fee", t.tender_fee != null ? inr(t.tender_fee, { fallback: "—" }) : "Refer docs"],
          ["Closing", <ClosingChip key="c" iso={t.closing_date} />], ["L1 price", res?.bids?.[0]?.quoted_price ? inr(res.bids[0].quoted_price) : "—"]].map(([l, v]) => (
          <Card key={l as string} className="px-3 py-2.5"><div className="label">{l}</div><div className="mt-1 text-[15px] font-semibold num">{v}</div></Card>
        ))}
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-[1fr_340px]">
        <Tabs defaultValue={res ? "result" : "overview"}>
          <TabsList>
            <TabsTrigger value="overview">Overview</TabsTrigger>
            <TabsTrigger value="result">Bids & result{res ? ` (${res.num_bids})` : ""}</TabsTrigger>
            <TabsTrigger value="boq">BOQ{t.boq_items.length ? ` (${t.boq_items.length})` : ""}</TabsTrigger>
            <TabsTrigger value="documents">Documents</TabsTrigger>
            <TabsTrigger value="updates">Updates{t.corrigenda.length + t.changes.length ? ` (${t.corrigenda.length + t.changes.length})` : ""}</TabsTrigger>
          </TabsList>

          <TabsContent value="overview" className="space-y-4 pt-4">
            <Card><CardHeader title="Work description" /><CardBody className="whitespace-pre-line text-sm leading-relaxed">{t.description || "Refer to tender documents."}</CardBody></Card>
            <Card><CardHeader title="Scope of work" /><CardBody className="text-sm leading-relaxed">{t.scope_of_work || "Refer to tender documents."}</CardBody></Card>
            <Card>
              <CardHeader title="Eligibility (as published)" subtitle="Upload the full documents for a cited, requirement-by-requirement check against your company profile." action={<Button asChild size="sm" variant="outline"><Link href={`/analysis?tender_id=${t.id}`}>Check my eligibility</Link></Button>} />
              <CardBody className="text-sm leading-relaxed">{t.eligibility || "Please refer to the tender documents."}</CardBody>
            </Card>
            {t.required_documents?.length > 0 && (
              <Card><CardHeader title={`Documents required (${t.required_documents.length})`} />
                <CardBody><ul className="grid gap-1.5 text-sm sm:grid-cols-2">{t.required_documents.map((d: any) => <li key={d.name} className="flex items-center gap-2"><Badge tone="slate">{d.group}</Badge>{d.name}</li>)}</ul></CardBody>
              </Card>
            )}
            {t.similar?.length > 0 && (
              <Card><CardHeader title="Similar open tenders" />
                <CardBody className="divide-y p-0">{t.similar.map((s: any) => (
                  <Link key={s.id} href={`/tenders/${s.id}`} className="flex items-center justify-between gap-3 px-4 py-2.5 text-sm hover:bg-muted/50"><span className="line-clamp-1">{s.title}</span><span className="shrink-0 text-muted-foreground num">{inr(s.estimated_value)}</span></Link>
                ))}</CardBody>
              </Card>
            )}
          </TabsContent>

          <TabsContent value="result" className="space-y-4 pt-4">
            {!res ? <Empty title="No result published yet">Bidder details appear once technical bids are opened.</Empty> : (
              <>
                <Card>
                  <CardHeader title="Timeline" />
                  <CardBody>
                    <ol className="flex flex-wrap gap-x-8 gap-y-3">
                      {res.timeline.map((s: any) => (
                        <li key={s.stage} className="flex items-center gap-2 text-sm"><span className="h-2.5 w-2.5 rounded-full bg-accent" /><span className="capitalize">{s.stage.replace("_", " ")}</span><span className="text-muted-foreground num">{date(s.date)}</span></li>
                      ))}
                    </ol>
                  </CardBody>
                </Card>
                {res.winner && (
                  <Card className="border-amber-200 dark:border-amber-900">
                    <CardBody className="flex flex-wrap items-center gap-4">
                      <Trophy className="h-6 w-6 text-amber-500" />
                      <div><div className="label">Awarded to</div><Link href={`/companies/${res.winner.id}`} className="text-lg font-semibold hover:text-accent">{res.winner.name}</Link></div>
                      <div><div className="label">Contract value</div><div className="text-lg font-semibold num">{inr(res.awarded_value)}</div></div>
                      {t.estimated_value && res.awarded_value && <div><div className="label">vs estimate</div><div className="text-lg font-semibold num">{pct(((res.awarded_value - t.estimated_value) / t.estimated_value) * 100)}</div></div>}
                      <div><div className="label">AOC</div><div className="text-sm num">{res.aoc_reference || "—"} · {date(res.awarded_at)}</div></div>
                    </CardBody>
                  </Card>
                )}
                <Card>
                  <CardHeader title={`Bidders (${res.num_bids})`} subtitle={`${res.qualified} technically qualified${res.outcome_complete ? "" : " · outcome data incomplete"}`} />
                  <div className="overflow-x-auto">
                    <table className="w-full min-w-[720px] text-sm">
                      <thead className="bg-muted/60 text-left text-xs uppercase tracking-wide text-muted-foreground">
                        <tr><th className="px-4 py-2">Rank</th><th className="px-4 py-2">Bidder</th><th className="px-4 py-2 text-right">Quoted price</th><th className="px-4 py-2 text-right">vs L1</th><th className="px-4 py-2 text-right">vs estimate</th><th className="px-4 py-2">Technical</th><th className="px-4 py-2">Outcome</th></tr>
                      </thead>
                      <tbody>
                        {res.bids.map((b: any) => (
                          <tr key={b.bidder.id} className={cn("border-t", b.rank === 1 && "bg-amber-50/50 dark:bg-amber-950/20")}>
                            <td className="px-4 py-2 font-semibold">{b.rank_label}</td>
                            <td className="px-4 py-2"><Link href={`/companies/${b.bidder.id}`} className="font-medium hover:text-accent">{b.bidder.name}</Link>{b.bidder.is_msme && <Badge tone="slate" className="ml-1.5">MSME</Badge>}</td>
                            <td className="px-4 py-2 text-right num">{inr(b.quoted_price, { fallback: "—" })}</td>
                            <td className="px-4 py-2 text-right num">{b.pct_above_l1 != null ? (b.pct_above_l1 === 0 ? "L1" : `+${b.pct_above_l1.toFixed(2)}%`) : "—"}</td>
                            <td className="px-4 py-2 text-right num">{b.pct_vs_estimate != null ? `${b.pct_vs_estimate > 0 ? "+" : ""}${b.pct_vs_estimate.toFixed(1)}%` : "—"}</td>
                            <td className="px-4 py-2">{b.technical_status === "qualified" ? <Badge tone="green">Qualified</Badge> : b.technical_status === "rejected" ? <Badge tone="red" title={b.rejection_reason || ""}>Rejected</Badge> : <Badge>Unknown</Badge>}{b.rejection_reason && <div className="mt-0.5 text-xs text-muted-foreground">{b.rejection_reason}</div>}</td>
                            <td className="px-4 py-2 capitalize">{b.outcome.replace("_", " ")}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </Card>
                {res.documents?.length > 0 && <Card><CardHeader title="Result documents" /><CardBody className="flex flex-wrap gap-2">{res.documents.map((d: any) => <Badge key={d.name} tone="slate"><FileText className="h-3 w-3" />{d.name}</Badge>)}</CardBody></Card>}
              </>
            )}
          </TabsContent>

          <TabsContent value="boq" className="space-y-4 pt-4">
            {comp?.has_prices && (
              <Card>
                <CardHeader title="BOQ bid comparison" subtitle="Unit prices by bidder; lowest per item highlighted." action={user && <Button size="sm" variant="outline" onClick={() => download(`/api/tenders/${t.id}/boq-comparison/export`).catch((e) => toast(errorText(e), "error"))}><Download className="h-4 w-4" /> Excel</Button>} />
                <div className="overflow-x-auto">
                  <table className="w-full text-sm" style={{ minWidth: 520 + comp.bidders.length * 140 }}>
                    <thead className="bg-muted/60 text-left text-xs text-muted-foreground">
                      <tr><th className="px-3 py-2">#</th><th className="px-3 py-2">Item</th><th className="px-3 py-2 text-right">Qty</th><th className="px-3 py-2 text-right">Est. rate</th>
                        {comp.bidders.map((b: any) => <th key={b.submission_id} className="px-3 py-2 text-right">{b.bidder.name}<div className="font-normal">L{b.rank ?? "–"}</div></th>)}
                        <th className="px-3 py-2 text-right">Spread</th></tr>
                    </thead>
                    <tbody>
                      {comp.rows.map((r: any) => (
                        <tr key={r.boq_item_id} className="border-t">
                          <td className="px-3 py-2 text-muted-foreground">{r.line_no}</td>
                          <td className="max-w-[280px] px-3 py-2">{r.description}</td>
                          <td className="whitespace-nowrap px-3 py-2 text-right num">{r.quantity?.toLocaleString("en-IN")} {r.unit}</td>
                          <td className="px-3 py-2 text-right num">{inr(r.estimated_rate, { compact: false, fallback: "—" })}</td>
                          {r.cells.map((c: any) => (
                            <td key={c.submission_id} className={cn("px-3 py-2 text-right num", c.is_lowest && "bg-emerald-50 font-semibold text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300")}>
                              {inr(c.unit_price, { compact: false, fallback: "—" })}
                              {c.pct_above_lowest ? <div className="text-[11px] font-normal text-muted-foreground">+{c.pct_above_lowest.toFixed(1)}%</div> : null}
                            </td>
                          ))}
                          <td className="px-3 py-2 text-right num">{r.spread_pct != null ? `${r.spread_pct.toFixed(1)}%` : "—"}</td>
                        </tr>
                      ))}
                      <tr className="border-t bg-muted/40 font-semibold">
                        <td colSpan={4} className="px-3 py-2">Total (items with prices)</td>
                        {comp.totals.map((x: any) => <td key={x.submission_id} className="px-3 py-2 text-right num">{inr(x.total)}</td>)}<td />
                      </tr>
                    </tbody>
                  </table>
                </div>
              </Card>
            )}
            {t.boq_items.length ? (
              <Card>
                <CardHeader title="Bill of quantities" subtitle="As published in the tender" />
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[640px] text-sm">
                    <thead className="bg-muted/60 text-left text-xs uppercase text-muted-foreground"><tr><th className="px-3 py-2">#</th><th className="px-3 py-2">Description</th><th className="px-3 py-2 text-right">Qty</th><th className="px-3 py-2">Unit</th><th className="px-3 py-2 text-right">Est. rate</th><th className="px-3 py-2 text-right">Est. amount</th><th className="px-3 py-2">Approved makes</th></tr></thead>
                    <tbody>{t.boq_items.map((b: any) => (
                      <tr key={b.id} className="border-t"><td className="px-3 py-2 text-muted-foreground">{b.line_no}</td><td className="px-3 py-2">{b.description}</td><td className="px-3 py-2 text-right num">{b.quantity?.toLocaleString("en-IN")}</td><td className="px-3 py-2">{b.unit}</td>
                        <td className="px-3 py-2 text-right num">{inr(b.estimated_rate, { compact: false, fallback: "—" })}</td><td className="px-3 py-2 text-right num">{inr(b.estimated_amount, { fallback: "—" })}</td>
                        <td className="px-3 py-2 text-xs">{b.approved_makes?.join(" / ") || "—"}</td></tr>
                    ))}</tbody>
                  </table>
                </div>
              </Card>
            ) : <Empty title="No BOQ available">This tender's BOQ was not published in a machine-readable form.</Empty>}
          </TabsContent>

          <TabsContent value="documents" className="pt-4">
            <Card>
              <CardHeader title="Tender documents" subtitle={t.data_origin === "synthetic" ? "Demo record — document links are placeholders." : "Download from the official portal."} />
              <CardBody className="divide-y p-0">
                {t.documents.length ? t.documents.map((d: any) => (
                  <div key={d.id} className="flex items-center justify-between gap-3 px-4 py-2.5 text-sm">
                    <span className="flex items-center gap-2"><FileText className="h-4 w-4 text-muted-foreground" />{d.name}{d.is_mandatory && <Badge tone="slate">Mandatory</Badge>}</span>
                    <span className="text-xs text-muted-foreground">{d.doc_type.toUpperCase()}{d.size_bytes ? ` · ${(d.size_bytes / 1e6).toFixed(1)} MB` : ""}</span>
                  </div>
                )) : <p className="px-4 py-6 text-sm text-muted-foreground">No documents listed.</p>}
              </CardBody>
            </Card>
          </TabsContent>

          <TabsContent value="updates" className="space-y-4 pt-4">
            <Card>
              <CardHeader title="Corrigenda" />
              <CardBody className="space-y-3 text-sm">
                {t.corrigenda.length ? t.corrigenda.map((c: any) => (
                  <div key={c.id}><div className="font-medium">{c.title} <span className="font-normal text-muted-foreground">· {date(c.published_date)}</span></div>
                    {c.changes.map((ch: any, i: number) => <div key={i} className="mt-1 text-muted-foreground">{ch.field.replace("_", " ")}: <span className="line-through">{date(ch.before)}</span> → <span className="font-medium text-foreground">{date(ch.after)}</span></div>)}</div>
                )) : <p className="text-muted-foreground">No corrigenda.</p>}
              </CardBody>
            </Card>
            <Card>
              <CardHeader title="Detected changes" subtitle="Changes our ingestion noticed at the source" />
              <CardBody className="space-y-2 text-sm">
                {t.changes.length ? t.changes.map((c: any, i: number) => <div key={i}><span className="font-medium">{c.field}</span> changed {date(c.detected_at, true)}: <span className="text-muted-foreground">{String(c.before).slice(0, 80)} → {String(c.after).slice(0, 80)}</span></div>) : <p className="text-muted-foreground">No changes detected since first seen.</p>}
              </CardBody>
            </Card>
          </TabsContent>
        </Tabs>

        <div className="space-y-4">
          <Card>
            <CardHeader title="Key facts" />
            <CardBody className="py-1">
              <Fact label="Published">{date(t.published_date)}</Fact>
              <Fact label="Closing">{date(t.closing_date, true)}</Fact>
              <Fact label="Bid opening">{date(t.bid_opening_date, true)}</Fact>
              <Fact label="Pre-bid meeting">{date(t.pre_bid_date)}</Fact>
              <Fact label="Tender type"><span className="capitalize">{t.tender_type}</span></Fact>
              <Fact label="Form of contract">{t.form_of_contract}</Fact>
              <Fact label="Period of work">{t.period_of_work_days ? `${t.period_of_work_days} days` : null}</Fact>
              <Fact label="Bid validity">{t.bid_validity_days ? `${t.bid_validity_days} days` : null}</Fact>
              <Fact label="Reference no.">{t.reference_number}</Fact>
              {t.funding_agency && <Fact label="Funding agency">{t.funding_agency}</Fact>}
            </CardBody>
          </Card>
          <Card>
            <CardHeader title="Source & freshness" />
            <CardBody className="space-y-1.5 text-sm">
              <div>Portal: <span className="font-medium">{t.portal_info?.name}</span></div>
              <div className="text-muted-foreground">Access method: {t.portal_info?.access_method || "—"}</div>
              <div>Last updated at source: <span className="num">{date(t.last_updated, true)}</span></div>
              <div>Last checked: <span className="num">{date(t.last_seen_at, true)}</span></div>
              {t.source_url && t.data_origin !== "synthetic" && <a className="link break-all" href={t.source_url} target="_blank" rel="noreferrer">{t.source_url}</a>}
            </CardBody>
          </Card>
          {user && <Notes tenderId={t.id} saved={t.saved} />}
        </div>
      </div>
    </div>
  );
}
