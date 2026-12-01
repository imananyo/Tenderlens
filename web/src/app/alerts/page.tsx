"use client";

import { Bell, Eye, Pencil, Send, Trash2 } from "lucide-react";
import Link from "next/link";
import * as React from "react";

import { Badge, Button, Card, CardBody, CardHeader, Checkbox, Dialog, Empty, Field, Input, Select, Skeleton, Textarea, useToast } from "@/components/ui";
import { api, errorText } from "@/lib/api";
import { useRequireAuth } from "@/lib/auth";
import { count, date, inr } from "@/lib/format";
import { useApi } from "@/lib/use-api";

const STATES = ["Andhra Pradesh", "Assam", "Bihar", "Chhattisgarh", "Delhi", "Gujarat", "Haryana", "Jharkhand", "Karnataka", "Kerala", "Madhya Pradesh", "Maharashtra", "Odisha", "Punjab", "Rajasthan", "Tamil Nadu", "Telangana", "Uttar Pradesh", "Uttarakhand", "West Bengal"];
const PRESETS = [["Road & highway", "road, highway, bituminous"], ["Building construction", "building construction, construction of building"], ["Solar & renewable", "solar, photovoltaic, inverter"], ["IT hardware", "laptop, desktop, computer"], ["Software", "software development, application, portal"], ["CCTV & security", "cctv, surveillance camera"]];

type Form = { id?: number; name: string; keywords: string; negative: string; states: string[]; categories: string; organisations: string; portals: string; value_min: string; value_max: string; closing_within_days: string; frequency: string; email: boolean; include_demo_data: boolean };
const EMPTY: Form = { name: "", keywords: "", negative: "", states: [], categories: "", organisations: "", portals: "", value_min: "", value_max: "", closing_within_days: "", frequency: "daily", email: true, include_demo_data: false };

function toPayload(f: Form) {
  const list = (s: string) => s.split(/[,\n]/).map((x) => x.trim()).filter(Boolean);
  const criteria: Record<string, any> = { keywords: list(f.keywords), negative_keywords: list(f.negative) };
  if (f.states.length) criteria.states = f.states;
  if (f.categories) criteria.categories = list(f.categories);
  if (f.organisations) criteria.organisations = list(f.organisations);
  if (f.portals) criteria.portals = list(f.portals).map((p) => p.toLowerCase());
  if (f.value_min) criteria.value_min = Number(f.value_min) * 1e5;
  if (f.value_max) criteria.value_max = Number(f.value_max) * 1e5;
  if (f.closing_within_days) criteria.closing_within_days = Number(f.closing_within_days);
  return { name: f.name || criteria.keywords.slice(0, 3).join(", ") || "My alert", criteria, frequency: f.frequency, channels: f.email ? ["in_app", "email"] : ["in_app"], is_active: true, include_demo_data: f.include_demo_data };
}

function fromAlert(a: any): Form {
  const c = a.criteria || {};
  return { id: a.id, name: a.name, keywords: (c.keywords || []).join(", "), negative: (c.negative_keywords || []).join(", "), states: c.states || [], categories: (c.categories || []).join(", "),
    organisations: (c.organisations || []).join(", "), portals: (c.portals || []).join(", "), value_min: c.value_min ? String(c.value_min / 1e5) : "", value_max: c.value_max ? String(c.value_max / 1e5) : "",
    closing_within_days: c.closing_within_days ? String(c.closing_within_days) : "", frequency: a.frequency, email: (a.channels || []).includes("email"), include_demo_data: a.include_demo_data };
}

export default function AlertsPage() {
  const user = useRequireAuth();
  const toast = useToast();
  const { data: alerts, loading, reload } = useApi<any[]>(user ? "/api/alerts" : null, [user?.id]);
  const { data: notes, reload: reloadNotes } = useApi<any>(user ? "/api/notifications" : null, [user?.id]);
  const [f, setF] = React.useState<Form>(EMPTY);
  const [preview, setPreview] = React.useState<any>(null);
  const [busy, setBusy] = React.useState(false);
  const set = (patch: Partial<Form>) => setF((x) => ({ ...x, ...patch }));

  const doPreview = async () => {
    try { setPreview(await api("/api/alerts/preview", { body: toPayload(f) })); } catch (e) { toast(errorText(e), "error"); }
  };
  const save = async () => {
    setBusy(true);
    try {
      if (f.id) await api(`/api/alerts/${f.id}`, { method: "PUT", body: toPayload(f) });
      else await api("/api/alerts", { body: toPayload(f) });
      toast(f.id ? "Alert updated" : "Alert created");
      setF(EMPTY);
      setPreview(null);
      reload();
    } catch (e) { toast(errorText(e), "error"); } finally { setBusy(false); }
  };
  const del = async (id: number) => { if (!confirm("Delete this alert?")) return; await api(`/api/alerts/${id}`, { method: "DELETE" }); reload(); };
  const sendNow = async (id: number) => {
    try { const r = await api<any>(`/api/alerts/${id}/send-now`, { method: "POST" }); toast(r.sent ? `Sent ${r.sent} matching tenders` : "No new matches to send"); reloadNotes(); reload(); }
    catch (e) { toast(errorText(e), "error"); }
  };

  if (!user) return null;
  return (
    <div className="page">
      <h1 className="h1">Alerts & tracking</h1>
      <p className="mt-1 text-sm text-muted-foreground">Get new matching tenders in-app and by email (daily digests arrive at 9:00 AM IST with an Excel sheet). Saved tenders get deadline reminders and status-change notices automatically.</p>
      <div className="mt-5 grid gap-6 lg:grid-cols-[1fr_400px]">
        <Card>
          <CardHeader title={f.id ? "Edit alert" : "Create an alert"} subtitle="Empty fields mean “all”." action={f.id ? <Button size="sm" variant="ghost" onClick={() => setF(EMPTY)}>Cancel edit</Button> : undefined} />
          <CardBody className="space-y-4">
            <Field label="Alert name"><Input value={f.name} onChange={(e) => set({ name: e.target.value })} placeholder="e.g. Road works in Bengal" /></Field>
            <Field label="Keywords" hint="One per line or comma-separated. A tender matches if it contains any of them.">
              <Textarea value={f.keywords} onChange={(e) => set({ keywords: e.target.value })} placeholder="road, highway, bituminous" />
            </Field>
            <div className="flex flex-wrap gap-1.5">{PRESETS.map(([l, k]) => <button key={l} type="button" onClick={() => set({ keywords: f.keywords ? `${f.keywords}, ${k}` : k, name: f.name || l })} className="rounded-full border px-2.5 py-0.5 text-xs hover:border-accent">+ {l}</button>)}</div>
            <Field label="Exclude keywords"><Input value={f.negative} onChange={(e) => set({ negative: e.target.value })} placeholder="maintenance, repair" /></Field>
            <Field label="States">
              <div className="flex flex-wrap gap-1.5">{STATES.map((s) => (
                <button key={s} type="button" onClick={() => set({ states: f.states.includes(s) ? f.states.filter((x) => x !== s) : [...f.states, s] })} className={`rounded-full border px-2.5 py-0.5 text-xs ${f.states.includes(s) ? "border-accent bg-blue-50 text-accent dark:bg-blue-950" : ""}`}>{s}</button>
              ))}</div>
            </Field>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Organisations (contains)"><Input value={f.organisations} onChange={(e) => set({ organisations: e.target.value })} placeholder="Public Works, NHAI" /></Field>
              <Field label="Categories"><Input value={f.categories} onChange={(e) => set({ categories: e.target.value })} placeholder="Road Construction" /></Field>
              <Field label="Portals (codes)"><Input value={f.portals} onChange={(e) => set({ portals: e.target.value })} placeholder="gem, cppp, worldbank" /></Field>
              <Field label="Closing within (days)"><Input inputMode="numeric" value={f.closing_within_days} onChange={(e) => set({ closing_within_days: e.target.value })} placeholder="Any" /></Field>
              <Field label="Min value (₹ lakh)"><Input inputMode="decimal" value={f.value_min} onChange={(e) => set({ value_min: e.target.value })} /></Field>
              <Field label="Max value (₹ lakh)"><Input inputMode="decimal" value={f.value_max} onChange={(e) => set({ value_max: e.target.value })} /></Field>
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Frequency"><Select value={f.frequency} onChange={(e) => set({ frequency: e.target.value })} className="w-full"><option value="instant">Instant (each new tender)</option><option value="daily">Daily digest at 9 AM</option><option value="weekly">Weekly (Monday)</option></Select></Field>
              <div className="space-y-2 pt-6"><Checkbox label="Also send by email" checked={f.email} onChange={(v) => set({ email: v })} /></div>
            </div>
            <div className="flex flex-wrap gap-2"><Button onClick={save} loading={busy}>{f.id ? "Save changes" : "Create alert"}</Button><Button variant="outline" onClick={doPreview}><Eye className="h-4 w-4" /> Preview matches</Button></div>
          </CardBody>
        </Card>

        <div className="space-y-4">
          <Card>
            <CardHeader title={`My alerts (${alerts?.length || 0})`} />
            <CardBody className="space-y-2 p-3">
              {loading && <Skeleton className="h-16" />}
              {alerts && !alerts.length && <Empty icon={<Bell className="h-5 w-5" />} title="No alerts yet" />}
              {alerts?.map((a) => (
                <div key={a.id} className="rounded-md border p-3 text-sm">
                  <div className="flex items-start justify-between gap-2"><div className="font-medium">{a.name}</div><Badge tone={a.frequency === "instant" ? "blue" : "slate"} className="capitalize">{a.frequency}</Badge></div>
                  <div className="mt-1 text-xs text-muted-foreground">{(a.criteria.keywords || []).slice(0, 5).join(", ") || "All keywords"}{a.criteria.states?.length ? ` · ${a.criteria.states.join(", ")}` : ""}{a.criteria.value_min ? ` · ≥ ${inr(a.criteria.value_min)}` : ""}</div>
                  <div className="mt-1 text-xs text-muted-foreground">{count(a.total_matches_sent)} sent · last run {date(a.last_run_at, true)}</div>
                  <div className="mt-2 flex gap-1"><Button size="sm" variant="ghost" onClick={() => { setF(fromAlert(a)); window.scrollTo({ top: 0, behavior: "smooth" }); }}><Pencil className="h-3.5 w-3.5" /> Edit</Button><Button size="sm" variant="ghost" onClick={() => sendNow(a.id)}><Send className="h-3.5 w-3.5" /> Send now</Button><Button size="sm" variant="ghost" onClick={() => del(a.id)} aria-label="Delete alert"><Trash2 className="h-3.5 w-3.5" /></Button></div>
                </div>
              ))}
            </CardBody>
          </Card>
          <Card>
            <CardHeader title="Recent notifications" action={notes?.unread ? <Button size="sm" variant="ghost" onClick={() => api("/api/notifications/read", { method: "POST" }).then(reloadNotes)}>Mark read</Button> : undefined} />
            <CardBody className="max-h-[360px] space-y-2 overflow-y-auto p-3">
              {!notes?.items?.length && <p className="py-4 text-center text-sm text-muted-foreground">Nothing yet.</p>}
              {notes?.items?.slice(0, 20).map((n: any) => (
                <Link key={n.id} href={n.link || "#"} className={`block rounded-md border p-2.5 text-sm hover:bg-muted ${n.is_read ? "" : "border-blue-200 dark:border-blue-900"}`}>
                  <div className="font-medium">{n.title}</div><div className="mt-0.5 line-clamp-2 whitespace-pre-line text-xs text-muted-foreground">{n.body}</div>
                  <div className="mt-1 text-[11px] text-muted-foreground">{date(n.created_at, true)}{n.email_status !== "none" ? ` · email ${n.email_status}` : ""}</div>
                </Link>
              ))}
            </CardBody>
          </Card>
        </div>
      </div>
      <Dialog open={!!preview} onOpenChange={(o) => !o && setPreview(null)} title={`${count(preview?.total || 0)} tenders match right now`} description={preview?.description} wide>
        <ul className="divide-y text-sm">{preview?.items?.map((t: any) => <li key={t.id} className="py-2"><Link href={`/tenders/${t.id}`} className="font-medium hover:text-accent">{t.title}</Link><div className="text-xs text-muted-foreground">{t.buyer?.name} · {inr(t.estimated_value)} · closes {date(t.closing_date)}</div></li>)}</ul>
        {!preview?.items?.length && <p className="text-sm text-muted-foreground">No current matches{f.include_demo_data ? "" : " (demo tenders are excluded unless you include them)"}. New tenders will be checked as they arrive.</p>}
      </Dialog>
    </div>
  );
}
