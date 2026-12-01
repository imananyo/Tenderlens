"use client";

import { FileUp, Sparkles, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import * as React from "react";
import { Suspense } from "react";

import { Badge, Button, Card, CardBody, CardHeader, Empty, Input, Skeleton, cn, useToast } from "@/components/ui";
import { api, errorText } from "@/lib/api";
import { useRequireAuth } from "@/lib/auth";
import { date } from "@/lib/format";
import { useApi } from "@/lib/use-api";

const ACCEPT = ".pdf,.docx,.xlsx,.xls,.csv,.txt";

function Inner() {
  const user = useRequireAuth();
  const sp = useSearchParams();
  const router = useRouter();
  const toast = useToast();
  const tenderId = sp.get("tender_id");
  const { data: tender } = useApi<any>(tenderId ? `/api/tenders/${tenderId}` : null);
  const { data: list, loading, reload } = useApi<any[]>(user ? "/api/documents" : null, [user?.id]);
  const { data: ai } = useApi<any>("/api/documents/ai-status");
  const [files, setFiles] = React.useState<File[]>([]);
  const [title, setTitle] = React.useState("");
  const [drag, setDrag] = React.useState(false);
  const [busy, setBusy] = React.useState(false);
  const inputRef = React.useRef<HTMLInputElement>(null);

  const add = (fl: FileList | null) => {
    if (!fl) return;
    const ok = Array.from(fl).filter((f) => ACCEPT.split(",").some((e) => f.name.toLowerCase().endsWith(e)));
    if (ok.length < fl.length) toast("Some files were skipped — supported: PDF, DOCX, XLSX, XLS, CSV, TXT", "error");
    setFiles((cur) => [...cur, ...ok].slice(0, 12));
  };
  const submit = async () => {
    const form = new FormData();
    files.forEach((f) => form.append("files", f));
    if (tenderId) form.append("tender_id", tenderId);
    if (title) form.append("title", title);
    setBusy(true);
    try {
      const r = await api<any>("/api/documents", { form });
      router.push(`/analysis/${r.id}`);
    } catch (e) { toast(errorText(e), "error"); setBusy(false); }
  };
  const remove = async (id: number) => {
    if (!confirm("Delete this analysis and its uploaded files?")) return;
    try { await api(`/api/documents/${id}`, { method: "DELETE" }); reload(); } catch (e) { toast(errorText(e), "error"); }
  };

  if (!user) return null;
  return (
    <div className="page">
      <h1 className="h1">AI tender document analysis</h1>
      <p className="mt-1 max-w-3xl text-sm text-muted-foreground">Upload the tender notice, RFP, BOQ, specifications and corrigenda. We extract eligibility, required documents, scope, dates, money and risks — every item cited to its file and page — and check them against your company profile.</p>

      <div className="mt-5 grid gap-6 lg:grid-cols-[1fr_360px]">
        <Card>
          <CardHeader title="New analysis" subtitle={tender ? <>For <Link href={`/tenders/${tender.id}`} className="link">{tender.public_id}</Link> — {tender.title.slice(0, 90)}</> : "Up to 12 files, 40 MB each"} />
          <CardBody className="space-y-4">
            <div
              onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)}
              onDrop={(e) => { e.preventDefault(); setDrag(false); add(e.dataTransfer.files); }}
              onClick={() => inputRef.current?.click()}
              role="button" tabIndex={0} onKeyDown={(e) => e.key === "Enter" && inputRef.current?.click()}
              className={cn("flex cursor-pointer flex-col items-center justify-center rounded-lg border-2 border-dashed px-6 py-10 text-center transition-colors", drag ? "border-accent bg-blue-50 dark:bg-blue-950" : "hover:bg-muted/50")}
            >
              <FileUp className="h-8 w-8 text-accent" />
              <div className="mt-2 font-medium">Drop tender documents here or click to choose</div>
              <div className="text-sm text-muted-foreground">PDF (incl. scanned, with OCR), DOCX, Excel BOQs, CSV, TXT</div>
              <input ref={inputRef} type="file" multiple accept={ACCEPT} className="hidden" data-testid="file-input" onChange={(e) => { add(e.target.files); e.target.value = ""; }} />
            </div>
            {files.length > 0 && (
              <ul className="divide-y rounded-md border text-sm">
                {files.map((f, i) => (
                  <li key={i} className="flex items-center justify-between px-3 py-2"><span className="truncate">{f.name}</span>
                    <span className="flex items-center gap-3 text-xs text-muted-foreground">{(f.size / 1e6).toFixed(2)} MB<button onClick={() => setFiles((c) => c.filter((_, j) => j !== i))} aria-label={`Remove ${f.name}`}><Trash2 className="h-4 w-4" /></button></span></li>
                ))}
              </ul>
            )}
            <Input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Title (optional — detected from the document)" aria-label="Analysis title" />
            <Button onClick={submit} disabled={!files.length} loading={busy} variant="accent" size="lg"><Sparkles className="h-4 w-4" /> Analyse {files.length || ""} file{files.length === 1 ? "" : "s"}</Button>
          </CardBody>
        </Card>
        <div className="space-y-4">
          <Card>
            <CardHeader title="How it works" />
            <CardBody>
              <ol className="list-decimal space-y-1.5 pl-5 text-sm text-muted-foreground">
                <li>Text is extracted page by page (OCR for scanned pages).</li>
                <li>Each file is classified (NIT, RFP, BOQ, corrigendum…).</li>
                <li>Rules extract amounts, dates, criteria and documents with exact quotes.</li>
                <li>An AI model adds a summary; any AI item whose quote is not on the cited page is discarded.</li>
                <li>Your company profile is checked requirement by requirement.</li>
              </ol>
              <Link href="/settings?tab=company" className="mt-3 inline-block text-sm text-accent">Complete your company profile →</Link>
            </CardBody>
          </Card>
          {ai && (
            <Card>
              <CardHeader title="Analysis engine" />
              <CardBody className="space-y-1.5 text-sm">
                <div>AI model: {ai.available ? <Badge tone="green">{ai.active}{ai.model ? ` · ${ai.model}` : ""}</Badge> : <Badge tone="amber">Rules only</Badge>}</div>
                <div>OCR: {ai.ocr_available ? <Badge tone="green">Tesseract ready</Badge> : <Badge tone="amber">Not installed</Badge>}</div>
                {!ai.available && <p className="text-xs text-muted-foreground">Without a model, extraction and Q&A still work using rules and retrieval; summaries are shorter.</p>}
              </CardBody>
            </Card>
          )}
        </div>
      </div>

      <h2 className="h2 mt-8">Your analyses</h2>
      <div className="mt-3">
        {loading && <Skeleton className="h-24" />}
        {list && !list.length && <Empty title="No analyses yet">Upload a tender document to get started.</Empty>}
        {list && list.length > 0 && (
          <div className="overflow-x-auto rounded-lg border bg-card">
            <table className="w-full min-w-[720px] text-sm">
              <thead className="bg-muted/60 text-left text-xs uppercase text-muted-foreground"><tr><th className="px-4 py-2">Title</th><th className="px-4 py-2">Files</th><th className="px-4 py-2">Status</th><th className="px-4 py-2">Readiness</th><th className="px-4 py-2">Created</th><th /></tr></thead>
              <tbody>{list.map((r) => (
                <tr key={r.id} className="border-t">
                  <td className="max-w-[360px] px-4 py-2"><Link href={`/analysis/${r.id}`} className="line-clamp-1 font-medium hover:text-accent">{r.title}</Link></td>
                  <td className="px-4 py-2 text-muted-foreground">{r.documents.length}</td>
                  <td className="px-4 py-2"><Badge tone={r.status === "done" ? "green" : r.status === "failed" ? "red" : "amber"}>{r.status}</Badge></td>
                  <td className="px-4 py-2">{r.readiness_status || "—"}</td>
                  <td className="px-4 py-2 num">{date(r.created_at, true)}</td>
                  <td className="px-4 py-2 text-right"><button onClick={() => remove(r.id)} className="text-muted-foreground hover:text-red-600" aria-label="Delete analysis"><Trash2 className="h-4 w-4" /></button></td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}

export default function AnalysisPage() {
  return <Suspense><Inner /></Suspense>;
}
