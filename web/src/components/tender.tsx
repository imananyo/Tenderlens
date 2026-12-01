"use client";

import { Bookmark, BookmarkCheck, Building2, CalendarClock, ExternalLink, MapPin, ThumbsDown, Trophy } from "lucide-react";
import Link from "next/link";
import * as React from "react";

import { Badge, Button, cn, useToast } from "@/components/ui";
import { api, errorText } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { STATUS_LABEL, closingLabel, date, inr, money } from "@/lib/format";
import type { Tender } from "@/lib/types";

export function StatusBadge({ status }: { status: string }) {
  const tone = ({ active: "green", under_evaluation: "amber", awarded: "indigo", closed: "slate", cancelled: "red" } as const)[status] || "neutral";
  return <Badge tone={tone as any}>{STATUS_LABEL[status] || status}</Badge>;
}

export function OriginBadge({ origin }: { origin: string }) {
  if (origin === "synthetic") return <Badge tone="violet" title="Fictional demonstration record — not a real tender">Demo data</Badge>;
  if (origin === "unverified_import") return <Badge tone="amber" title="Imported from a file; not yet verified against the official source">Unverified import</Badge>;
  return <Badge tone="blue" title="Ingested from an official public source">Verified source</Badge>;
}

export function ClosingChip({ iso }: { iso: string | null }) {
  const c = closingLabel(iso);
  return (
    <span className={cn("inline-flex items-center gap-1 text-[13px] num", c.tone === "danger" && "font-medium text-red-600", c.tone === "warn" && "font-medium text-amber-700 dark:text-amber-400", c.tone === "muted" && "text-muted-foreground")}>
      <CalendarClock className="h-3.5 w-3.5" aria-hidden /> {c.text}
    </span>
  );
}

export function SaveButton({ tender, onChange, compact }: { tender: Tender; onChange?: (saved: boolean) => void; compact?: boolean }) {
  const { user } = useAuth();
  const toast = useToast();
  const [saved, setSaved] = React.useState(!!tender.saved);
  const [busy, setBusy] = React.useState(false);
  if (!user) return null;
  const toggle = async () => {
    setBusy(true);
    try {
      if (saved) await api(`/api/tenders/${tender.id}/save`, { method: "DELETE" });
      else await api(`/api/tenders/${tender.id}/save`, { method: "PUT", body: {} });
      setSaved(!saved);
      onChange?.(!saved);
      toast(saved ? "Removed from saved tenders" : "Saved — you'll get deadline reminders");
    } catch (e) { toast(errorText(e), "error"); } finally { setBusy(false); }
  };
  return (
    <Button variant={saved ? "subtle" : "outline"} size="sm" onClick={toggle} loading={busy} aria-pressed={saved}>
      {saved ? <BookmarkCheck className="h-4 w-4 text-accent" /> : <Bookmark className="h-4 w-4" />}{!compact && (saved ? "Saved" : "Save")}
    </Button>
  );
}

export function TenderCard({ t, onReject }: { t: Tender; onReject?: (id: number) => void }) {
  const { user } = useAuth();
  const toast = useToast();
  const reject = async () => {
    try {
      await api(`/api/tenders/${t.id}/save`, { method: "PUT", body: { is_rejected: true } });
      onReject?.(t.id);
      toast("Hidden from your searches");
    } catch (e) { toast(errorText(e), "error"); }
  };
  return (
    <article className="rounded-lg border bg-card p-4 shadow-card transition-shadow hover:shadow-md" data-testid="tender-card">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[13px] text-muted-foreground">
            {t.buyer && <Link href={`/buyers/${t.buyer.slug}`} className="inline-flex min-w-0 items-center gap-1 font-medium text-foreground hover:text-accent"><Building2 className="h-3.5 w-3.5 shrink-0" /> <span className="truncate">{t.buyer.name}</span></Link>}
            {(t.city || t.state || t.scope === "global") && <span className="inline-flex items-center gap-1"><MapPin className="h-3.5 w-3.5" />{[t.city, t.state || t.country].filter(Boolean).join(", ")}</span>}
            {t.published_date && <span>Published {date(t.published_date)}</span>}
          </div>
          <Link href={`/tenders/${t.id}`} className="mt-1.5 line-clamp-2 block text-[15px] font-semibold leading-snug text-foreground hover:text-accent">{t.title}</Link>
          <div className="mt-2 flex flex-wrap items-center gap-1.5">
            <StatusBadge status={t.status} />
            <OriginBadge origin={t.data_origin} />
            {t.portal && <Badge>{t.portal.name.replace(/\s*\(.+\)/, "")}</Badge>}
            {t.category && <Badge tone="slate">{t.category}</Badge>}
            <Badge tone="slate" className="capitalize">{t.procurement_type}</Badge>
          </div>
        </div>
      </div>
      <div className="mt-3 flex flex-wrap items-center justify-between gap-3 border-t pt-3">
        <div className="flex flex-wrap items-center gap-x-5 gap-y-1">
          <span className="text-[15px] font-semibold num" title="Estimated value">{t.currency === "INR" ? inr(t.estimated_value) : money(t.estimated_value, t.currency)}</span>
          {t.emd ? <span className="text-[13px] text-muted-foreground num">EMD {inr(t.emd)}</span> : t.emd === 0 ? <span className="text-[13px] text-muted-foreground">No EMD</span> : null}
          <ClosingChip iso={t.closing_date} />
          {t.l1?.price && (
            <span className="inline-flex items-center gap-1 text-[13px] num"><Trophy className="h-3.5 w-3.5 text-amber-500" /> L1 {inr(t.l1.price)} · <Link href={`/companies/${t.l1.bidder.id}`} className="link">{t.l1.bidder.name}</Link></span>
          )}
        </div>
        <div className="flex items-center gap-1.5">
          {t.source_url && t.data_origin !== "synthetic" && (
            <Button asChild variant="ghost" size="sm"><a href={t.source_url} target="_blank" rel="noreferrer" title="Open on the official portal"><ExternalLink className="h-4 w-4" /> Source</a></Button>
          )}
          {user && onReject && <Button variant="ghost" size="sm" onClick={reject} title="Not relevant — hide from searches"><ThumbsDown className="h-4 w-4" /></Button>}
          <SaveButton tender={t} compact />
        </div>
      </div>
    </article>
  );
}

export function TenderRowsTable({ items }: { items: Tender[] }) {
  return (
    <div className="overflow-x-auto rounded-lg border bg-card">
      <table className="w-full min-w-[860px] text-sm">
        <thead className="bg-muted/60 text-left text-xs uppercase tracking-wide text-muted-foreground">
          <tr><th className="px-3 py-2">Tender</th><th className="px-3 py-2">Organisation</th><th className="px-3 py-2">Location</th><th className="px-3 py-2 text-right">Value</th><th className="px-3 py-2">Closing</th><th className="px-3 py-2">Status</th><th className="px-3 py-2">L1</th></tr>
        </thead>
        <tbody>
          {items.map((t) => (
            <tr key={t.id} className="border-t align-top hover:bg-muted/40">
              <td className="max-w-[380px] px-3 py-2"><Link href={`/tenders/${t.id}`} className="line-clamp-2 font-medium hover:text-accent">{t.title}</Link><div className="mt-0.5 flex gap-1.5 text-xs text-muted-foreground">{t.public_id}{t.data_origin === "synthetic" && <span className="text-violet-600">· demo</span>}</div></td>
              <td className="max-w-[220px] px-3 py-2">{t.buyer?.name || "—"}</td>
              <td className="px-3 py-2">{[t.city, t.state || t.country].filter(Boolean).join(", ")}</td>
              <td className="px-3 py-2 text-right num">{t.currency === "INR" ? inr(t.estimated_value) : money(t.estimated_value, t.currency)}</td>
              <td className="whitespace-nowrap px-3 py-2 num">{date(t.closing_date)}</td>
              <td className="px-3 py-2"><StatusBadge status={t.status} /></td>
              <td className="px-3 py-2 num">{t.l1?.price ? <span>{inr(t.l1.price)}<div className="text-xs text-muted-foreground">{t.l1.bidder.name}</div></span> : "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
