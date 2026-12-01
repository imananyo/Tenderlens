"use client";

import { AlertTriangle, Check, CheckCircle2, CircleDashed, Download, FileText, HelpCircle, Info, Loader2, RefreshCw, Send, XCircle } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import * as React from "react";
import ReactMarkdown from "react-markdown";

import { Badge, Button, Card, CardBody, CardHeader, Dialog, Empty, ErrorBanner, Input, Skeleton, Tabs, TabsContent, TabsList, TabsTrigger, cn, useToast } from "@/components/ui";
import { api, download, errorText } from "@/lib/api";
import { useRequireAuth } from "@/lib/auth";
import { inr } from "@/lib/format";
import type { Finding } from "@/lib/types";

type Cite = { doc: string; page: number; page_label: string; quote?: string; doc_id?: number };
const CiteCtx = React.createContext<(c: Cite) => void>(() => {});

function CitationChip({ c }: { c: Cite }) {
  const open = React.useContext(CiteCtx);
  return (
    <button onClick={() => open(c)} className="inline-flex items-center gap-1 rounded border border-blue-200 bg-blue-50 px-1.5 py-0.5 text-[11px] font-medium text-blue-700 hover:bg-blue-100 dark:border-blue-900 dark:bg-blue-950 dark:text-blue-300" title={c.quote}>
      <FileText className="h-3 w-3" />{c.doc.length > 22 ? c.doc.slice(0, 20) + "…" : c.doc} · {c.page_label}
    </button>
  );
}

function FindingRow({ f, showSeverity }: { f: Finding; showSeverity?: boolean }) {
  const [open, setOpen] = React.useState(false);
  const sev = f.severity;
  return (
    <li className="border-b py-2.5 last:border-b-0">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-[13px] text-muted-foreground">{f.label}</span>
            {showSeverity && sev && <Badge tone={sev === "high" ? "red" : sev === "medium" ? "amber" : "slate"}>{sev === "check" ? "review" : sev}</Badge>}
            {f.method === "llm" && <Badge tone="violet" title="Extracted by the AI model and verified against the quoted text">AI · verified quote</Badge>}
          </div>
          <div className="mt-0.5 text-sm font-medium">{f.value}</div>
        </div>
        <CitationChip c={f} />
      </div>
      <button onClick={() => setOpen((o) => !o)} className="mt-1 text-xs text-accent">{open ? "Hide quote" : "Show quote"}</button>
      {open && <blockquote className="mt-1 border-l-2 border-accent/50 pl-3 text-[13px] italic text-muted-foreground">“{f.quote}”</blockquote>}
    </li>
  );
}

function Section({ title, items, empty, showSeverity, subtitle }: { title: string; items: Finding[]; empty: string; showSeverity?: boolean; subtitle?: string }) {
  return (
    <Card>
      <CardHeader title={`${title} (${items.length})`} subtitle={subtitle} />
      <CardBody className="py-1">{items.length ? <ul>{items.map((f, i) => <FindingRow key={i} f={f} showSeverity={showSeverity} />)}</ul> : <p className="py-4 text-sm text-muted-foreground">{empty}</p>}</CardBody>
    </Card>
  );
}

const STATUS_ICON: Record<string, React.ReactNode> = {
  met: <CheckCircle2 className="h-4 w-4 text-emerald-600" aria-label="Met" />, not_met: <XCircle className="h-4 w-4 text-red-600" aria-label="Not met" />,
  unknown: <HelpCircle className="h-4 w-4 text-amber-600" aria-label="Unknown" />, info: <Info className="h-4 w-4 text-blue-600" aria-label="Information" />,
};

function Gauge({ value, label, invert }: { value: number | null; label: string; invert?: boolean }) {
  const v = value ?? 0;
  const good = invert ? v <= 35 : v >= 70;
  const mid = invert ? v <= 65 : v >= 45;
  const color = value == null ? "var(--series-other)" : good ? "#0aac23" : mid ? "#f2a600" : "#dc3c3d";
  const word = value == null ? "" : invert ? (good ? "Low" : mid ? "Moderate" : "High") : good ? "Strong" : mid ? "Fair" : "Weak";
  return (
    <div className="flex items-center gap-3">
      <svg width="64" height="64" viewBox="0 0 36 36" aria-hidden><circle cx="18" cy="18" r="15.5" fill="none" stroke="hsl(var(--muted))" strokeWidth="4" /><circle cx="18" cy="18" r="15.5" fill="none" stroke={color} strokeWidth="4" strokeDasharray={`${(v / 100) * 97.4} 97.4`} strokeLinecap="round" transform="rotate(-90 18 18)" /></svg>
      <div><div className="label">{label}</div><div className="text-xl font-semibold num">{value == null ? "—" : `${value}/100`}</div>{word && <div className="text-xs text-muted-foreground">{word}</div>}</div>
    </div>
  );
}

function Chat({ rid, initial }: { rid: number; initial: any[] }) {
  const toast = useToast();
  const [msgs, setMsgs] = React.useState<any[]>(initial);
  const [q, setQ] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const end = React.useRef<HTMLDivElement>(null);
  React.useEffect(() => { end.current?.scrollIntoView({ block: "nearest" }); }, [msgs]);
  const ask = async (question: string) => {
    if (!question.trim()) return;
    setMsgs((m) => [...m, { role: "user", content: question }]);
    setQ("");
    setBusy(true);
    try {
      const r = await api<any>(`/api/documents/${rid}/ask`, { body: { question } });
      setMsgs((m) => [...m, { role: "assistant", content: r.answer, citations: r.citations, method: r.method }]);
    } catch (e) { toast(errorText(e), "error"); setMsgs((m) => m.slice(0, -1)); } finally { setBusy(false); }
  };
  const SUGGEST = ["Am I eligible for this tender?", "What documents do I need?", "What is the minimum turnover?", "What is the EMD?", "What could cause rejection?", "Summarise the BOQ", "Explain the payment terms", "What are the technical requirements?"];
  return (
    <Card className="flex h-[620px] flex-col">
      <CardHeader title="Ask about these documents" subtitle="Answers cite the file and page; unanswerable questions say so." />
      <div className="flex-1 space-y-3 overflow-y-auto p-4">
        {!msgs.length && <div className="flex flex-wrap gap-1.5">{SUGGEST.map((s) => <button key={s} onClick={() => ask(s)} className="rounded-full border px-2.5 py-1 text-xs hover:border-accent hover:text-accent">{s}</button>)}</div>}
        {msgs.map((m, i) => (
          <div key={i} className={cn("max-w-[92%] rounded-lg px-3 py-2 text-sm", m.role === "user" ? "ml-auto bg-primary text-primary-foreground" : "bg-muted")}>
            {m.role === "user" ? m.content : <div className="prose-chat"><ReactMarkdown>{m.content}</ReactMarkdown></div>}
            {m.citations?.length > 0 && <div className="mt-2 flex flex-wrap gap-1">{m.citations.map((c: any, j: number) => <CitationChip key={j} c={c} />)}</div>}
          </div>
        ))}
        {busy && <div className="flex items-center gap-2 text-sm text-muted-foreground"><Loader2 className="h-4 w-4 animate-spin" /> Reading the documents…</div>}
        <div ref={end} />
      </div>
      <form className="flex gap-2 border-t p-3" onSubmit={(e) => { e.preventDefault(); ask(q); }}>
        <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ask a question…" aria-label="Question" disabled={busy} />
        <Button type="submit" disabled={busy || !q.trim()} aria-label="Send"><Send className="h-4 w-4" /></Button>
      </form>
    </Card>
  );
}

export default function AnalysisReport() {
  const user = useRequireAuth();
  const { id } = useParams<{ id: string }>();
  const toast = useToast();
  const [r, setR] = React.useState<any>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [cite, setCite] = React.useState<Cite | null>(null);
  const [pageText, setPageText] = React.useState<any>(null);

  const load = React.useCallback(() => api(`/api/documents/${id}`).then(setR).catch((e) => setError(errorText(e))), [id]);
  React.useEffect(() => { if (user) load(); }, [user, load]);
  React.useEffect(() => {
    if (!r || r.status === "done" || r.status === "failed") return;
    const t = setInterval(load, 1500);
    return () => clearInterval(t);
  }, [r, load]);
  React.useEffect(() => {
    if (!cite || !r) { setPageText(null); return; }
    const doc = r.documents.find((d: any) => d.filename === cite.doc) || r.documents.find((d: any) => d.id === cite.doc_id);
    if (!doc) return;
    api(`/api/documents/${id}/pages/${doc.id}/${cite.page}`).then(setPageText).catch(() => setPageText({ text: "Page text unavailable." }));
  }, [cite, r, id]);

  const fileInput = React.useRef<HTMLInputElement>(null);
  const [adding, setAdding] = React.useState(false);
  const addDocuments = async (files: FileList | null) => {
    if (!files?.length) return;
    const form = new FormData();
    Array.from(files).forEach((f) => form.append("files", f));
    setAdding(true);
    try { const res = await api<any>(`/api/documents/${id}/files`, { form }); toast(`${res.added} document(s) added — re-analysing`); load(); }
    catch (e) { toast(errorText(e), "error"); } finally { setAdding(false); if (fileInput.current) fileInput.current.value = ""; }
  };

  const refreshReadiness = async () => {
    try { const rd = await api(`/api/documents/${id}/readiness`, { method: "POST" }); setR((x: any) => ({ ...x, readiness: rd })); toast("Readiness recalculated with your current profile"); }
    catch (e) { toast(errorText(e), "error"); }
  };

  if (!user) return null;
  if (error) return <div className="page"><ErrorBanner message={error} /></div>;
  if (!r) return <div className="page space-y-3"><Skeleton className="h-8 w-1/2" /><Skeleton className="h-64" /></div>;

  const running = r.status !== "done" && r.status !== "failed";
  const rep = r.report || {};
  const rd = r.readiness || {};
  const ov = rep.overview || {};

  const highlight = (text: string, quote?: string) => {
    if (!quote) return text;
    const norm = (s: string) => s.replace(/\s+/g, " ");
    const t = norm(text);
    const qn = norm(quote).slice(0, 160);
    const i = t.toLowerCase().indexOf(qn.toLowerCase().slice(0, 60));
    if (i < 0) return t;
    return <>{t.slice(0, i)}<mark className="bg-yellow-200 dark:bg-yellow-700/60">{t.slice(i, i + qn.length)}</mark>{t.slice(i + qn.length)}</>;
  };

  return (
    <CiteCtx.Provider value={setCite}>
      <div className="page">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <Link href="/analysis" className="text-sm text-muted-foreground hover:text-foreground">← All analyses</Link>
            <h1 className="mt-1 text-xl font-semibold leading-snug md:text-2xl">{r.title}</h1>
            <div className="mt-1.5 flex flex-wrap gap-1.5">{r.documents.map((d: any) => <Badge key={d.id} tone="slate"><FileText className="h-3 w-3" />{d.filename} · {d.doc_type.toUpperCase()} · {d.pages} {d.pages === 1 ? "page" : "pages"}</Badge>)}</div>
          </div>
          {r.status === "done" && (
            <div className="flex flex-wrap gap-2">
              <input ref={fileInput} type="file" multiple accept=".pdf,.docx,.xlsx,.xls,.csv,.txt" className="hidden" onChange={(e) => addDocuments(e.target.files)} aria-label="Add documents" />
              <Button variant="outline" loading={adding} onClick={() => fileInput.current?.click()}><FileText className="h-4 w-4" /> Add documents</Button>
              <Button variant="outline" onClick={() => download(`/api/documents/${id}/export?fmt=xlsx`).catch((e) => toast(errorText(e), "error"))}><Download className="h-4 w-4" /> Excel</Button>
              <Button variant="outline" onClick={() => download(`/api/documents/${id}/export?fmt=md`).catch((e) => toast(errorText(e), "error"))}>Markdown</Button>
            </div>
          )}
        </div>

        {(running || r.status === "failed") && (
          <Card className="mt-5">
            <CardHeader title={running ? "Analysing documents…" : "Analysis failed"} subtitle={r.error || undefined} action={r.status === "failed" && <Button size="sm" variant="outline" onClick={() => api(`/api/documents/${id}/rerun`, { method: "POST" }).then(load)}><RefreshCw className="h-4 w-4" /> Retry</Button>} />
            <CardBody>
              <ol className="space-y-2">
                {r.progress.map((p: any) => (
                  <li key={p.stage} className="flex items-start gap-2.5 text-sm">
                    {p.status === "done" ? <Check className="mt-0.5 h-4 w-4 text-emerald-600" /> : p.status === "running" ? <Loader2 className="mt-0.5 h-4 w-4 animate-spin text-accent" /> : p.status === "warning" ? <AlertTriangle className="mt-0.5 h-4 w-4 text-amber-600" /> : <CircleDashed className="mt-0.5 h-4 w-4 text-muted-foreground" />}
                    <div><div className={cn(p.status === "pending" && "text-muted-foreground")}>{p.label}</div>{p.detail && <div className="text-xs text-muted-foreground">{p.detail}</div>}</div>
                  </li>
                ))}
              </ol>
            </CardBody>
          </Card>
        )}

        {r.status === "done" && (
          <>
            <div className="mt-5 grid gap-4 lg:grid-cols-[1fr_360px]">
              <Card>
                <CardHeader title="Bid readiness" subtitle={rd.basis} action={<Button size="sm" variant="ghost" onClick={refreshReadiness}><RefreshCw className="h-4 w-4" /> Recheck</Button>} />
                <CardBody>
                  <div className="flex flex-wrap items-center gap-6">
                    <div>
                      <div className="label">Eligibility</div>
                      <div className={cn("mt-1 inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-[15px] font-semibold",
                        rd.status === "eligible" ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300" : rd.status === "not_eligible" ? "bg-red-50 text-red-700 dark:bg-red-950 dark:text-red-300" : "bg-amber-50 text-amber-800 dark:bg-amber-950 dark:text-amber-300")}>
                        {rd.status === "eligible" ? <CheckCircle2 className="h-4 w-4" /> : rd.status === "not_eligible" ? <XCircle className="h-4 w-4" /> : <HelpCircle className="h-4 w-4" />}{rd.status_label}
                      </div>
                    </div>
                    <Gauge value={rd.readiness_score} label="Bid readiness" />
                    <Gauge value={rd.risk_score} label="Risk score" invert />
                  </div>
                  {!rd.has_profile && <p className="mt-3 rounded-md bg-amber-50 px-3 py-2 text-sm text-amber-900 dark:bg-amber-950 dark:text-amber-200">Add your turnover, experience, certifications and documents in <Link href="/settings?tab=company" className="underline">your company profile</Link> to get a verdict.</p>}
                  <ul className="mt-4 divide-y rounded-md border">
                    {(rd.requirements || []).map((q: any, i: number) => (
                      <li key={i} className="flex flex-wrap items-start gap-2.5 px-3 py-2 text-sm">
                        {STATUS_ICON[q.status]}<div className="min-w-0 flex-1"><span className="font-medium">{q.label}</span>{!q.hard && <Badge className="ml-1.5">advisory</Badge>}<div className="text-muted-foreground">{q.detail}</div></div>
                        {q.source && <CitationChip c={q.source} />}
                      </li>
                    ))}
                    {!rd.requirements?.length && <li className="px-3 py-3 text-sm text-muted-foreground">No eligibility requirements were found in the documents.</li>}
                  </ul>
                </CardBody>
              </Card>
              <Card>
                <CardHeader title="Recommendations" />
                <CardBody><ul className="list-disc space-y-1.5 pl-5 text-sm">{(rd.recommendations || []).map((x: string, i: number) => <li key={i}>{x}</li>)}</ul>
                  {!rd.recommendations?.length && <p className="text-sm text-muted-foreground">Nothing to flag.</p>}</CardBody>
              </Card>
            </div>

            <div className="mt-5 grid gap-5 xl:grid-cols-[1fr_420px]">
              <div className="min-w-0">
                {rep.pending_manual_documents?.length > 0 && (
                  <Card className="mb-4 border-amber-300 dark:border-amber-800">
                    <CardHeader title={`${rep.pending_manual_documents.length} attachment(s) to download yourself`} subtitle="GeM does not allow these files to be downloaded automatically. Open each link, save the file, then use “Add documents” above to include it — the analysis re-runs with them." />
                    <CardBody className="space-y-1 text-sm">
                      {rep.pending_manual_documents.map((m: any) => <div key={m.url}><a href={m.url} target="_blank" rel="noreferrer" className="link break-all">{m.url.split("/").pop()}</a> <span className="text-xs text-muted-foreground">— {m.reason}</span></div>)}
                    </CardBody>
                  </Card>
                )}
                <Card className="mb-4">
                  <CardHeader title="Summary" subtitle={rep.summary?.method?.startsWith("llm") ? `AI summary (${rep.summary.method.slice(4)}) grounded in the uploaded documents` : rep.summary?.method === "gem_form" ? "Written from the GeM bid form's own fields — every value below links to its page" : "Assembled from extracted facts"} />
                  <CardBody className="text-sm leading-relaxed">{rep.summary?.text}</CardBody>
                </Card>
                <Tabs defaultValue="overview">
                  <TabsList>
                    <TabsTrigger value="overview">Overview</TabsTrigger>
                    <TabsTrigger value="eligibility">Eligibility ({rep.eligibility?.length || 0})</TabsTrigger>
                    <TabsTrigger value="scope">Scope & BOQ</TabsTrigger>
                    <TabsTrigger value="documents">Documents ({rep.documents?.length || 0})</TabsTrigger>
                    <TabsTrigger value="risks">Risks ({(rep.risks?.length || 0) + (rep.contradictions?.length || 0)})</TabsTrigger>
                    <TabsTrigger value="contacts">Contacts</TabsTrigger>
                  </TabsList>
                  <TabsContent value="overview" className="space-y-4 pt-4">
                    <Card>
                      <CardHeader title="Tender overview" />
                      <CardBody className="py-1">
                        <ul>{["title", "tender_id", "organisation", "estimated_value", "emd", "tender_fee", "submission_deadline", "bid_opening", "pre_bid", "completion_period", "bid_validity", "performance_security"].map((k) => {
                          const f = ov[k];
                          const label = { title: "Tender title", tender_id: "Tender ID", organisation: "Organisation", estimated_value: "Estimated contract value", emd: "EMD", tender_fee: "Tender fee", submission_deadline: "Submission deadline", bid_opening: "Bid opening", pre_bid: "Pre-bid meeting", completion_period: "Project duration", bid_validity: "Bid validity", performance_security: "Performance security" }[k];
                          return <li key={k} className="flex flex-wrap items-start justify-between gap-2 border-b py-2 text-sm last:border-b-0"><span className="text-muted-foreground">{label}</span>{f ? <span className="flex flex-wrap items-center justify-end gap-2 text-right font-medium">{f.unit === "inr" && typeof f.normalized === "number" ? `${f.value} (${inr(f.normalized)})` : f.value}<CitationChip c={f} /></span> : <span className="text-muted-foreground">Not found in documents</span>}</li>;
                        })}</ul>
                      </CardBody>
                    </Card>
                    {rep.bid_facts?.length > 0 && <Section title="Bid process (GeM form)" items={rep.bid_facts} empty="" subtitle="Bid type, evaluation, reverse auction, inspection and dispute clauses as printed in the bid document." />}
                    <Section title="Key dates" items={rep.key_dates || []} empty="No dates detected." />
                    <Section title="Payment terms" items={rep.payment_terms || []} empty="No payment terms detected." />
                  </TabsContent>
                  <TabsContent value="eligibility" className="space-y-4 pt-4">
                    <Section title="Eligibility & qualification" items={rep.eligibility || []} empty="No eligibility criteria found in the documents." subtitle="Only requirements stated in the documents are listed." />
                    <Section title="Disqualification conditions" items={rep.disqualification || []} empty="None detected." />
                  </TabsContent>
                  <TabsContent value="scope" className="space-y-4 pt-4">
                    {rep.scope?.summary && <Card><CardHeader title="Scope summary" /><CardBody className="text-sm">{rep.scope.summary}</CardBody></Card>}
                    <Section title="Scope & deliverables" items={rep.scope?.items || []} empty="No scope section detected." />
                    <Card>
                      <CardHeader title={`Bill of quantities (${rep.scope?.boq_summary?.lines || 0} lines)`} subtitle={rep.scope?.boq_summary?.total_amount ? `Total ≈ ${inr(rep.scope.boq_summary.total_amount)}` : undefined} />
                      {rep.scope?.boq?.length ? (
                        <div className="max-h-[420px] overflow-auto"><table className="w-full min-w-[620px] text-sm"><thead className="sticky top-0 bg-muted text-left text-xs uppercase text-muted-foreground"><tr><th className="px-3 py-2">Description</th><th className="px-3 py-2 text-right">Qty</th><th className="px-3 py-2">Unit</th><th className="px-3 py-2 text-right">Rate</th><th className="px-3 py-2 text-right">Amount</th><th className="px-3 py-2">Source</th></tr></thead>
                          <tbody>{rep.scope.boq.map((b: any, i: number) => <tr key={i} className="border-t"><td className="px-3 py-1.5">{b.description}</td><td className="px-3 py-1.5 text-right num">{b.quantity?.toLocaleString("en-IN") ?? "—"}</td><td className="px-3 py-1.5">{b.unit || "—"}</td><td className="px-3 py-1.5 text-right num">{inr(b.rate, { compact: false, fallback: "—" })}</td><td className="px-3 py-1.5 text-right num">{inr(b.amount, { fallback: "—" })}</td><td className="px-3 py-1.5"><CitationChip c={{ doc: b.doc, page: b.page, page_label: `p${b.page}`, quote: b.description }} /></td></tr>)}</tbody></table></div>
                      ) : <CardBody className="text-sm text-muted-foreground">No BOQ table detected. Upload the BOQ Excel for item-level analysis.</CardBody>}
                    </Card>
                  </TabsContent>
                  <TabsContent value="documents" className="space-y-4 pt-4">
                    <Card>
                      <CardHeader title="Compliance checklist" subtitle={rd.has_profile ? "Checked against documents marked available in your company profile" : "Add available documents to your profile to tick these off"} />
                      <CardBody className="py-1"><ul>{(rd.documents || []).map((d: any, i: number) => (
                        <li key={i} className="flex flex-wrap items-center justify-between gap-2 border-b py-2 text-sm last:border-b-0">
                          <span className="flex items-center gap-2">{d.available === true ? <CheckCircle2 className="h-4 w-4 text-emerald-600" /> : d.available === false ? <XCircle className="h-4 w-4 text-red-600" /> : <CircleDashed className="h-4 w-4 text-muted-foreground" />}{d.label}</span>
                          <CitationChip c={d.source} />
                        </li>))}
                        {!rd.documents?.length && <li className="py-3 text-sm text-muted-foreground">No document list detected.</li>}</ul></CardBody>
                    </Card>
                  </TabsContent>
                  <TabsContent value="risks" className="space-y-4 pt-4">
                    <Section title="Risk clauses" items={rep.risks || []} empty="No unusual clauses detected." showSeverity />
                    <Card>
                      <CardHeader title={`Contradictions (${rep.contradictions?.length || 0})`} subtitle="The same item stated differently in different places — raise a pre-bid query." />
                      <CardBody className="space-y-3">
                        {(rep.contradictions || []).map((c: any, i: number) => (
                          <div key={i} className="rounded-md border p-3 text-sm"><div className="font-medium">{c.label}</div>
                            <ul className="mt-1 space-y-1">{c.values.map((v: any, j: number) => <li key={j} className="flex flex-wrap items-center gap-2">{v.value} <CitationChip c={v} /></li>)}</ul></div>
                        ))}
                        {!rep.contradictions?.length && <p className="text-sm text-muted-foreground">No conflicting values found.</p>}
                      </CardBody>
                    </Card>
                    {rep.warnings?.length > 0 && <Card><CardHeader title="Processing notes" /><CardBody><ul className="list-disc pl-5 text-sm text-muted-foreground">{rep.warnings.map((w: string, i: number) => <li key={i}>{w}</li>)}</ul></CardBody></Card>}
                  </TabsContent>
                  <TabsContent value="contacts" className="pt-4"><Section title="Authority contacts" items={rep.contacts || []} empty="No contact details detected." /></TabsContent>
                </Tabs>
              </div>
              <div><Chat rid={r.id} initial={r.messages || []} /></div>
            </div>
          </>
        )}
        {r.status === "done" && !rep.eligibility && <Empty title="Empty report" />}

        <Dialog open={!!cite} onOpenChange={(o) => !o && setCite(null)} title={cite ? `${cite.doc} — ${cite.page_label}` : ""} wide description="Extracted page text; the cited passage is highlighted.">
          <div className="max-h-[60vh] overflow-y-auto whitespace-pre-wrap rounded-md border bg-muted/40 p-3 text-[13px] leading-relaxed">
            {pageText ? highlight(pageText.text, cite?.quote) : <Loader2 className="h-4 w-4 animate-spin" />}
          </div>
          {pageText?.ocr && <p className="mt-2 text-xs text-muted-foreground">This page was read with OCR — check the original for accuracy.</p>}
        </Dialog>
      </div>
    </CiteCtx.Provider>
  );
}
