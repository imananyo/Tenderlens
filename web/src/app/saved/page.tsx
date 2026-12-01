"use client";

import { Bookmark } from "lucide-react";
import Link from "next/link";
import * as React from "react";

import { ClosingChip, OriginBadge, StatusBadge } from "@/components/tender";
import { Badge, Button, Empty, Select, Skeleton, useToast } from "@/components/ui";
import { api, errorText } from "@/lib/api";
import { useRequireAuth } from "@/lib/auth";
import { inr } from "@/lib/format";
import { useApi } from "@/lib/use-api";

const STAGES = ["interested", "preparing", "submitted", "won", "lost"];

export default function SavedPage() {
  const user = useRequireAuth();
  const toast = useToast();
  const [stage, setStage] = React.useState("");
  const [showRejected, setShowRejected] = React.useState(false);
  const { data, loading, reload } = useApi<any[]>(user ? `/api/saved/tenders?include_rejected=${showRejected}${stage ? `&stage=${stage}` : ""}` : null, [user?.id]);
  const update = async (tid: number, body: any) => {
    try { await api(`/api/tenders/${tid}/save`, { method: "PUT", body }); reload(); } catch (e) { toast(errorText(e), "error"); }
  };
  const remove = async (tid: number) => { await api(`/api/tenders/${tid}/save`, { method: "DELETE" }); reload(); };
  if (!user) return null;
  return (
    <div className="page">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div><h1 className="h1">Saved tenders</h1><p className="mt-1 text-sm text-muted-foreground">Your bid pipeline. Saved tenders get reminders 3 days and 1 day before closing, plus status-change notices.</p></div>
        <div className="flex items-center gap-2">
          <Select value={stage} onChange={(e) => setStage(e.target.value)} aria-label="Stage"><option value="">All stages</option>{STAGES.map((s) => <option key={s} value={s}>{s[0].toUpperCase() + s.slice(1)}</option>)}</Select>
          <Button variant={showRejected ? "subtle" : "outline"} size="sm" onClick={() => setShowRejected((x) => !x)}>{showRejected ? "Hide" : "Show"} hidden</Button>
        </div>
      </div>
      <div className="mt-5">
        {loading && <Skeleton className="h-40" />}
        {data && !data.length && <Empty icon={<Bookmark className="h-6 w-6" />} title="Nothing saved yet" action={<Button asChild><Link href="/tenders">Find tenders</Link></Button>}>Use “Save” on any tender to track it here.</Empty>}
        {data && data.length > 0 && (
          <div className="overflow-x-auto rounded-lg border bg-card">
            <table className="w-full min-w-[900px] text-sm">
              <thead className="bg-muted/60 text-left text-xs uppercase text-muted-foreground"><tr><th className="px-4 py-2">Tender</th><th className="px-4 py-2 text-right">Value</th><th className="px-4 py-2">Deadline</th><th className="px-4 py-2">Status</th><th className="px-4 py-2">Stage</th><th className="px-4 py-2">Notes</th><th /></tr></thead>
              <tbody>{data.map((s) => (
                <tr key={s.id} className="border-t align-top">
                  <td className="max-w-[360px] px-4 py-2"><Link href={`/tenders/${s.tender.id}`} className="line-clamp-2 font-medium hover:text-accent">{s.tender.title}</Link><div className="mt-1 flex gap-1.5"><OriginBadge origin={s.tender.data_origin} />{s.is_rejected && <Badge tone="red">Hidden</Badge>}</div></td>
                  <td className="px-4 py-2 text-right num">{inr(s.tender.estimated_value)}</td>
                  <td className="px-4 py-2"><ClosingChip iso={s.tender.closing_date} /></td>
                  <td className="px-4 py-2"><StatusBadge status={s.tender.status} /></td>
                  <td className="px-4 py-2"><Select value={s.pipeline_stage} onChange={(e) => update(s.tender.id, { pipeline_stage: e.target.value })} className="h-8 text-[13px]" aria-label="Bid stage">{STAGES.map((x) => <option key={x} value={x}>{x[0].toUpperCase() + x.slice(1)}</option>)}</Select></td>
                  <td className="max-w-[220px] px-4 py-2 text-[13px] text-muted-foreground">{s.notes || "—"}</td>
                  <td className="px-4 py-2 text-right">{s.is_rejected ? <Button size="sm" variant="ghost" onClick={() => update(s.tender.id, { is_rejected: false })}>Unhide</Button> : <Button size="sm" variant="ghost" onClick={() => remove(s.tender.id)}>Remove</Button>}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
