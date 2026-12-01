"use client";

import { BarChart3, BellPlus, Download, LayoutList, Save, SlidersHorizontal, Table2, X } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import * as React from "react";

import { SearchBox } from "@/components/search-box";
import { TenderCard, TenderRowsTable } from "@/components/tender";
import { Badge, Button, Checkbox, Dialog, Empty, ErrorBanner, Field, Input, Select, Skeleton, cn, useToast } from "@/components/ui";
import { api, download, errorText } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { STATUS_LABEL, count } from "@/lib/format";
import type { Tender } from "@/lib/types";

type Facet = { value: string; label?: string; count: number };
type Resp = { total: number; page: number; page_size: number; items: Tender[]; description: string; mode_used: string; semantic_hits: number; query: any; facets?: Record<string, Facet[]> };

export type SearchPreset = {
  title: string;
  subtitle?: string;
  baseFilters?: Record<string, unknown>;
  defaultStatuses?: string[];
  defaultView?: "list" | "table";
  scope?: "india" | "global";
  extraFilters?: React.ReactNode;
  globalOptions?: { countries: string[]; agencies: string[]; sectors: string[] };
};

const LIST_KEYS = ["statuses", "states", "portals", "categories", "procurement_types", "tender_types", "data_origins", "countries", "funding_agencies", "sectors"] as const;

function readFilters(sp: URLSearchParams, preset: SearchPreset) {
  const f: Record<string, any> = {};
  for (const k of LIST_KEYS) {
    const v = sp.getAll(k);
    if (v.length) f[k] = v;
  }
  if (sp.get("status")) f.statuses = [sp.get("status")];
  if (sp.get("portal")) f.portals = [sp.get("portal")];
  if (sp.get("category")) f.categories = [sp.get("category")];
  if (sp.get("state")) f.states = [sp.get("state")];
  for (const k of ["value_min", "value_max", "emd_min", "emd_max", "closing_within_days"]) if (sp.get(k)) f[k] = Number(sp.get(k));
  if (sp.get("emd_required") === "yes" || sp.get("emd_required") === "no") f.emd_required = sp.get("emd_required");
  for (const k of ["published_from", "published_to", "closing_from", "closing_to"]) if (sp.get(k)) f[k] = sp.get(k);
  if (sp.get("search_boq") === "1") f.search_boq = true;
  if (!f.statuses && preset.defaultStatuses && !sp.has("all")) f.statuses = preset.defaultStatuses;
  return f;
}

/** EMD box value in rupees: accepts "50000", "50,000", "0.5 lakh" / "2L" / "1 cr"; empty → filter off. */
function emdRupees(raw: string): string | null {
  const m = raw.trim().toLowerCase().replace(/[₹,\s]/g, "").match(/^(\d+(?:\.\d+)?)(l|lakh|lac|lakhs|k|cr|crore)?$/);
  if (!m) return null;
  const mult = m[2]?.startsWith("l") ? 1e5 : m[2] === "k" ? 1e3 : m[2]?.startsWith("c") ? 1e7 : 1;
  return String(Math.round(Number(m[1]) * mult));
}

function FacetGroup({ title, items, selected, onToggle, labels, limit = 8 }: {
  title: string; items: Facet[]; selected: string[]; onToggle: (v: string) => void; labels?: Record<string, string>; limit?: number;
}) {
  const [more, setMore] = React.useState(false);
  const [filter, setFilter] = React.useState("");
  const all = [...items];
  for (const s of selected) if (!all.find((i) => i.value === s)) all.unshift({ value: s, count: 0 });
  const shown = all.filter((i) => !filter || (i.label || i.value).toLowerCase().includes(filter.toLowerCase())).slice(0, more ? 60 : limit);
  return (
    <div className="border-b py-3 last:border-b-0">
      <div className="mb-1.5 flex items-center justify-between">
        <span className="text-[13px] font-semibold">{title}</span>
        {selected.length > 0 && <Badge tone="blue">{selected.length}</Badge>}
      </div>
      {all.length > 10 && <Input value={filter} onChange={(e) => setFilter(e.target.value)} placeholder={`Filter ${title.toLowerCase()}…`} className="mb-1.5 h-8 text-[13px]" />}
      <div className="space-y-1">
        {shown.map((i) => (
          <label key={i.value} className="flex cursor-pointer items-center gap-2 text-[13px]">
            <input type="checkbox" className="h-3.5 w-3.5 accent-[hsl(var(--accent))]" checked={selected.includes(i.value)} onChange={() => onToggle(i.value)} />
            <span className="min-w-0 flex-1 truncate">{labels?.[i.value] || i.label || i.value}</span>
            <span className="text-xs text-muted-foreground num">{i.count ? count(i.count) : ""}</span>
          </label>
        ))}
        {!shown.length && <p className="text-xs text-muted-foreground">No options</p>}
      </div>
      {all.length > limit && <button className="mt-1.5 text-xs text-accent" onClick={() => setMore((m) => !m)}>{more ? "Show less" : `Show all ${all.length}`}</button>}
    </div>
  );
}

export function TenderSearch({ preset }: { preset: SearchPreset }) {
  const sp = useSearchParams();
  const router = useRouter();
  const toast = useToast();
  const { user } = useAuth();
  const q = sp.get("q") || "";
  const page = Number(sp.get("page") || 1);
  const sort = sp.get("sort") || "relevance";
  const mode = sp.get("mode") || "hybrid";
  const view = (sp.get("view") as "list" | "table") || preset.defaultView || "list";
  const filters = React.useMemo(() => readFilters(new URLSearchParams(sp.toString()), preset), [sp, preset]);
  const body = React.useMemo(() => ({ q, page, page_size: Number(sp.get("size") || 20), sort, mode, filters: { ...preset.baseFilters, ...filters, ...(preset.scope ? { scope: preset.scope } : {}) } }), [q, page, sort, mode, filters, preset, sp]);

  const [data, setData] = React.useState<Resp | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [railOpen, setRailOpen] = React.useState(false);
  const [saveOpen, setSaveOpen] = React.useState(false);
  const [alertOpen, setAlertOpen] = React.useState(false);
  const [name, setName] = React.useState("");
  const [freq, setFreq] = React.useState("daily");
  const [busy, setBusy] = React.useState(false);

  const load = React.useCallback(() => {
    setLoading(true);
    setError(null);
    api<Resp>("/api/tenders/search", { body })
      .then(setData)
      .catch((e) => setError(errorText(e)))
      .finally(() => setLoading(false));
  }, [body]);
  React.useEffect(() => { load(); }, [load]);

  const setParams = (mut: (p: URLSearchParams) => void, resetPage = true) => {
    const p = new URLSearchParams(sp.toString());
    mut(p);
    if (resetPage) p.delete("page");
    router.replace(`?${p.toString()}`, { scroll: false });
  };
  const toggleList = (key: string, value: string) => setParams((p) => {
    if (key === "statuses" && !p.getAll("statuses").length && preset.defaultStatuses) preset.defaultStatuses.forEach((s) => p.append("statuses", s));
    const cur = p.getAll(key);
    p.delete(key);
    ["status", "portal", "category", "state"].forEach((k) => { if (key.startsWith(k)) { const v = p.get(k); p.delete(k); if (v && !cur.includes(v)) cur.push(v); } });
    const next = cur.includes(value) ? cur.filter((x) => x !== value) : [...cur, value];
    next.forEach((v) => p.append(key, v));
    if (key === "statuses" && !next.length) p.set("all", "1"); else if (key === "statuses") p.delete("all");
  });
  const setOne = (key: string, value: string | null) => setParams((p) => { if (value === null || value === "") p.delete(key); else p.set(key, value); });
  const clearAll = () => router.replace(q ? `?q=${encodeURIComponent(q)}` : "?", { scroll: false });

  const sel = (k: string): string[] => (filters[k] as string[]) || [];
  const facets = data?.facets || {};
  const activeCount = Object.keys(filters).filter((k) => !(k === "statuses" && JSON.stringify(filters[k]) === JSON.stringify(preset.defaultStatuses))).length;

  const doExport = async (fmt: "xlsx" | "csv") => {
    if (!user) { router.push("/login"); return; }
    try { await download(`/api/tenders/export?fmt=${fmt}`, { ...body, page: 1 }, `tenders.${fmt}`); toast("Export downloaded"); }
    catch (e) { toast(errorText(e), "error"); }
  };
  const saveSearch = async () => {
    setBusy(true);
    try { await api("/api/saved/searches", { body: { name: name || q || "My search", query: { q, filters, sort, mode, path: window.location.pathname } } }); toast("Search saved"); setSaveOpen(false); }
    catch (e) { toast(errorText(e), "error"); } finally { setBusy(false); }
  };
  const createAlert = async () => {
    setBusy(true);
    const pq = data?.query || {};
    const criteria: Record<string, any> = { keywords: pq.any_of || [], negative_keywords: pq.exclude || [] };
    for (const k of ["states", "cities", "portals", "categories", "procurement_types", "value_min", "value_max", "emd_min", "emd_max", "emd_required", "organisations"]) if (pq[k] && (!Array.isArray(pq[k]) || pq[k].length)) criteria[k] = pq[k];
    if (preset.scope) criteria.scope = preset.scope;
    try { await api("/api/alerts", { body: { name: name || data?.description || "My alert", criteria, frequency: freq } }); toast("Alert created — manage it under Alerts"); setAlertOpen(false); }
    catch (e) { toast(errorText(e), "error"); } finally { setBusy(false); }
  };

  const rail = (
    <div className="text-sm">
      <div className="flex items-center justify-between pb-2">
        <span className="font-semibold">Filters</span>
        {activeCount > 0 && <button className="text-xs text-accent" onClick={clearAll}>Clear all</button>}
      </div>
      <div className="border-b py-3">
        <Checkbox label="Also search inside BOQ items" checked={!!filters.search_boq} onChange={(v) => setOne("search_boq", v ? "1" : null)} />
        <div className="mt-2 flex items-center gap-2">
          <span className="text-[13px] text-muted-foreground">Match</span>
          <Select value={mode} onChange={(e) => setOne("mode", e.target.value)} className="h-8 flex-1 text-[13px]" aria-label="Search mode">
            <option value="hybrid">Keywords + meaning</option><option value="keyword">Exact keywords</option><option value="semantic">Meaning only</option>
          </Select>
        </div>
      </div>
      <FacetGroup title="Status" items={facets.status || []} selected={sel("statuses")} onToggle={(v) => toggleList("statuses", v)} labels={STATUS_LABEL} />
      <div className="border-b py-3">
        <span className="text-[13px] font-semibold">Closing</span>
        <div className="mt-1.5 flex flex-wrap gap-1.5">
          {[["0", "Today"], ["7", "7 days"], ["15", "15 days"], ["30", "30 days"]].map(([d, l]) => (
            <button key={d} onClick={() => setOne("closing_within_days", String(filters.closing_within_days) === d ? null : d)} className={cn("rounded-full border px-2.5 py-0.5 text-xs", String(filters.closing_within_days) === d ? "border-accent bg-blue-50 text-accent dark:bg-blue-950" : "hover:bg-muted")}>{l}</button>
          ))}
        </div>
        <div className="mt-2 grid grid-cols-2 gap-1.5">
          <Input type="date" aria-label="Closing from" value={(filters.closing_from as string) || ""} onChange={(e) => setOne("closing_from", e.target.value)} className="h-8 px-2 text-xs" />
          <Input type="date" aria-label="Closing to" value={(filters.closing_to as string) || ""} onChange={(e) => setOne("closing_to", e.target.value)} className="h-8 px-2 text-xs" />
        </div>
        <span className="mt-2.5 block text-[13px] font-semibold">Published</span>
        <div className="mt-1.5 grid grid-cols-2 gap-1.5">
          <Input type="date" aria-label="Published from" value={(filters.published_from as string) || ""} onChange={(e) => setOne("published_from", e.target.value)} className="h-8 px-2 text-xs" />
          <Input type="date" aria-label="Published to" value={(filters.published_to as string) || ""} onChange={(e) => setOne("published_to", e.target.value)} className="h-8 px-2 text-xs" />
        </div>
      </div>
      <div className="border-b py-3">
        <span className="text-[13px] font-semibold">Tender value (₹ lakh)</span>
        <div className="mt-1.5 grid grid-cols-2 gap-1.5">
          <Input inputMode="decimal" placeholder="Min" aria-label="Minimum value in lakh" defaultValue={filters.value_min ? Number(filters.value_min) / 1e5 : ""} onBlur={(e) => setOne("value_min", e.target.value ? String(Number(e.target.value) * 1e5) : null)} className="h-8 text-xs" />
          <Input inputMode="decimal" placeholder="Max" aria-label="Maximum value in lakh" defaultValue={filters.value_max ? Number(filters.value_max) / 1e5 : ""} onBlur={(e) => setOne("value_max", e.target.value ? String(Number(e.target.value) * 1e5) : null)} className="h-8 text-xs" />
        </div>
      </div>
      <div className="border-b py-3">
        <span className="text-[13px] font-semibold">EMD (bid security)</span>
        <Select value={(filters.emd_required as string) || ""} onChange={(e) => { const v = e.target.value; setParams((p) => { if (v) p.set("emd_required", v); else p.delete("emd_required"); if (v === "no") { p.delete("emd_min"); p.delete("emd_max"); } }); }} className="mt-1.5 h-8 w-full text-xs" aria-label="EMD requirement">
          <option value="">Any EMD</option>
          <option value="no">No EMD required</option>
          <option value="yes">EMD required</option>
        </Select>
        <div className="mt-1.5 grid grid-cols-2 gap-1.5">
          <Input key={`emd-min-${filters.emd_min ?? ""}`} inputMode="numeric" placeholder="Min ₹" aria-label="Minimum EMD in rupees" disabled={filters.emd_required === "no"} defaultValue={filters.emd_min ?? ""} onBlur={(e) => setOne("emd_min", emdRupees(e.target.value))} className="h-8 text-xs" />
          <Input key={`emd-max-${filters.emd_max ?? ""}`} inputMode="numeric" placeholder="Max ₹" aria-label="Maximum EMD in rupees" disabled={filters.emd_required === "no"} defaultValue={filters.emd_max ?? ""} onBlur={(e) => setOne("emd_max", emdRupees(e.target.value))} className="h-8 text-xs" />
        </div>
        <p className="mt-1.5 text-[11px] leading-snug text-muted-foreground">EMD is read from each GeM bid document; bids not read yet are left out when an EMD filter is on.</p>
      </div>
      {preset.globalOptions ? (
        <>
          <FacetGroup title="Country" items={preset.globalOptions.countries.map((c) => ({ value: c, count: 0 }))} selected={sel("countries")} onToggle={(v) => toggleList("countries", v)} />
          <FacetGroup title="Funding agency" items={preset.globalOptions.agencies.map((c) => ({ value: c, count: 0 }))} selected={sel("funding_agencies")} onToggle={(v) => toggleList("funding_agencies", v)} />
        </>
      ) : (
        <FacetGroup title="State" items={facets.state || []} selected={sel("states")} onToggle={(v) => toggleList("states", v)} />
      )}
      <FacetGroup title="Portal / source" items={facets.portal || []} selected={sel("portals")} onToggle={(v) => toggleList("portals", v)} />
      <FacetGroup title="Category" items={facets.category || []} selected={sel("categories")} onToggle={(v) => toggleList("categories", v)} />
      <FacetGroup title="Procurement type" items={facets.procurement_type || []} selected={sel("procurement_types")} onToggle={(v) => toggleList("procurement_types", v)} labels={{ works: "Works", goods: "Goods", services: "Services" }} />
      <FacetGroup title="Tender type" items={facets.tender_type || []} selected={sel("tender_types")} onToggle={(v) => toggleList("tender_types", v)} labels={{ open: "Open", limited: "Limited", single: "Single", eoi: "EOI", rfq: "RFQ", auction: "Auction" }} />
      <FacetGroup title="Data origin" items={facets.data_origin || []} selected={sel("data_origins")} onToggle={(v) => toggleList("data_origins", v)} labels={{ verified: "Verified source", synthetic: "Demo data", unverified_import: "Unverified import" }} />
    </div>
  );

  return (
    <div className="page">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="h1">{preset.title}</h1>
          {preset.subtitle && <p className="mt-1 text-sm text-muted-foreground">{preset.subtitle}</p>}
        </div>
      </div>
      <div className="mt-4"><SearchBox initial={q} onSearch={(v) => setParams((p) => { if (v) p.set("q", v); else p.delete("q"); })} /></div>

      <div className="mt-5 flex gap-6">
        <aside className="hidden w-[270px] shrink-0 lg:block">
          <div className="sticky top-20 max-h-[calc(100vh-6rem)] overflow-y-auto rounded-lg border bg-card px-4 py-3 shadow-card">{rail}</div>
        </aside>
        {railOpen && (
          <div className="fixed inset-0 z-50 bg-black/40 lg:hidden" onClick={() => setRailOpen(false)}>
            <div className="absolute bottom-0 left-0 right-0 max-h-[80vh] overflow-y-auto rounded-t-xl bg-card p-4" onClick={(e) => e.stopPropagation()}>
              <div className="mb-2 flex justify-end"><button onClick={() => setRailOpen(false)} aria-label="Close filters"><X className="h-5 w-5" /></button></div>
              {rail}
            </div>
          </div>
        )}

        <section className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="text-sm text-muted-foreground" aria-live="polite">
              {loading ? "Searching…" : data ? <><span className="font-semibold text-foreground num">{count(data.total)}</span> results · <span>{data.description}</span>{data.semantic_hits > 0 && <span> · {data.semantic_hits} related by meaning</span>}</> : null}
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              <Button variant="outline" size="sm" className="lg:hidden" onClick={() => setRailOpen(true)}><SlidersHorizontal className="h-4 w-4" /> Filters{activeCount ? ` (${activeCount})` : ""}</Button>
              <Select value={sort} onChange={(e) => setOne("sort", e.target.value)} className="h-8 text-[13px]" aria-label="Sort">
                <option value="relevance">Most relevant</option><option value="newest">Newest</option><option value="closing_soon">Closing soon</option>
                <option value="value_desc">Value: high to low</option><option value="value_asc">Value: low to high</option>
              </Select>
              <div className="inline-flex rounded-md border p-0.5" role="group" aria-label="View">
                <button className={cn("rounded p-1.5", view === "list" && "bg-muted")} onClick={() => setOne("view", "list")} aria-label="Card view" aria-pressed={view === "list"}><LayoutList className="h-4 w-4" /></button>
                <button className={cn("rounded p-1.5", view === "table" && "bg-muted")} onClick={() => setOne("view", "table")} aria-label="Table view" aria-pressed={view === "table"}><Table2 className="h-4 w-4" /></button>
              </div>
              <Button asChild variant="outline" size="sm"><Link href={`/analytics?q=${encodeURIComponent(q)}`}><BarChart3 className="h-4 w-4" /> Analytics</Link></Button>
              <Button variant="outline" size="sm" onClick={() => doExport("xlsx")}><Download className="h-4 w-4" /> Excel</Button>
              <Button variant="ghost" size="sm" onClick={() => doExport("csv")}>CSV</Button>
              {user && <Button variant="outline" size="sm" onClick={() => { setName(q); setSaveOpen(true); }}><Save className="h-4 w-4" /> Save</Button>}
              {user && <Button variant="accent" size="sm" onClick={() => { setName(data?.description || q); setAlertOpen(true); }}><BellPlus className="h-4 w-4" /> Alert</Button>}
            </div>
          </div>

          <div className="mt-3 space-y-3">
            {error && <ErrorBanner message={error} onRetry={load} />}
            {loading && !data && Array.from({ length: 5 }).map((_, i) => <Skeleton key={i} className="h-[132px] w-full" />)}
            {data && !data.items.length && !loading && (
              <Empty title="No tenders match these filters" action={<Button variant="outline" onClick={clearAll}>Clear filters</Button>}>
                Try fewer filters, a broader keyword, or switch matching to “Keywords + meaning”.
              </Empty>
            )}
            {data && data.items.length > 0 && (
              <div className={cn("space-y-3 transition-opacity", loading && "opacity-60")}>
                {view === "table" ? <TenderRowsTable items={data.items} /> : data.items.map((t) => (
                  <TenderCard key={t.id} t={t} onReject={(id) => setData((d) => d && { ...d, items: d.items.filter((x) => x.id !== id), total: d.total - 1 })} />
                ))}
              </div>
            )}
          </div>

          {data && data.total > data.page_size && (
            <nav className="mt-5 flex flex-wrap items-center justify-between gap-2" aria-label="Pagination">
              <span className="text-sm text-muted-foreground">Page {data.page} of {Math.ceil(data.total / data.page_size)}</span>
              <div className="flex items-center gap-1.5">
                <Select value={String(data.page_size)} onChange={(e) => setOne("size", e.target.value)} className="h-8 text-[13px]" aria-label="Results per page">
                  {[10, 20, 50].map((n) => <option key={n} value={n}>{n} / page</option>)}
                </Select>
                <Button variant="outline" size="sm" disabled={page <= 1} onClick={() => setParams((p) => p.set("page", String(page - 1)), false)}>Previous</Button>
                <Button variant="outline" size="sm" disabled={page * data.page_size >= data.total} onClick={() => setParams((p) => p.set("page", String(page + 1)), false)}>Next</Button>
              </div>
            </nav>
          )}
        </section>
      </div>

      <Dialog open={saveOpen} onOpenChange={setSaveOpen} title="Save this search" description="Re-run it from your dashboard any time.">
        <Field label="Name"><Input value={name} onChange={(e) => setName(e.target.value)} autoFocus /></Field>
        <div className="mt-4 flex justify-end gap-2"><Button variant="outline" onClick={() => setSaveOpen(false)}>Cancel</Button><Button onClick={saveSearch} loading={busy}>Save search</Button></div>
      </Dialog>
      <Dialog open={alertOpen} onOpenChange={setAlertOpen} title="Create an alert from this search" description={data?.description}>
        <div className="space-y-3">
          <Field label="Alert name"><Input value={name} onChange={(e) => setName(e.target.value)} /></Field>
          <Field label="Frequency" hint="Daily digests arrive at 9:00 AM IST with an Excel attachment.">
            <Select value={freq} onChange={(e) => setFreq(e.target.value)} className="w-full"><option value="instant">As soon as new tenders arrive</option><option value="daily">Daily digest</option><option value="weekly">Weekly digest</option></Select>
          </Field>
        </div>
        <div className="mt-4 flex justify-end gap-2"><Button variant="outline" onClick={() => setAlertOpen(false)}>Cancel</Button><Button onClick={createAlert} loading={busy}>Create alert</Button></div>
      </Dialog>
    </div>
  );
}
