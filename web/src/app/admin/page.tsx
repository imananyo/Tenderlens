"use client";

import { Play, Upload } from "lucide-react";
import * as React from "react";

import { Kpi } from "@/components/charts";
import { Badge, Button, Card, CardBody, CardHeader, Dialog, Input, Select, Skeleton, Tabs, TabsContent, TabsList, TabsTrigger, useToast } from "@/components/ui";
import { api, errorText } from "@/lib/api";
import { useRequireAuth } from "@/lib/auth";
import { count, date } from "@/lib/format";
import { useApi } from "@/lib/use-api";

function Sources() {
  const toast = useToast();
  const { data, reload } = useApi<any[]>("/api/admin/sources");
  const run = async (key: string) => {
    try { await api(`/api/admin/sources/${key}/run`, { body: { limit: key === "worldbank" ? 200 : null } }); toast("Ingestion started — refresh runs in a moment"); setTimeout(reload, 4000); }
    catch (e) { toast(errorText(e), "error"); }
  };
  return (
    <div className="overflow-x-auto rounded-lg border bg-card">
      <table className="w-full min-w-[900px] text-sm">
        <thead className="bg-muted/60 text-left text-xs uppercase text-muted-foreground"><tr><th className="px-4 py-2">Source</th><th className="px-4 py-2">Access method</th><th className="px-4 py-2">State</th><th className="px-4 py-2">Last success</th><th className="px-4 py-2 text-right">Records</th><th /></tr></thead>
        <tbody>{data?.map((s) => (
          <tr key={s.key} className="border-t align-top">
            <td className="px-4 py-2"><div className="font-medium">{s.name}</div><div className="text-xs text-muted-foreground">{s.official_source}</div></td>
            <td className="max-w-[280px] px-4 py-2 text-[13px]">{s.access_method}{!s.enabled && <div className="text-xs text-muted-foreground">{s.notes}</div>}</td>
            <td className="px-4 py-2">{s.enabled ? <Badge tone="green">Enabled</Badge> : <Badge>Disabled</Badge>}{s.consecutive_failures > 0 && <Badge tone="red" className="ml-1">{s.consecutive_failures} failures</Badge>}</td>
            <td className="px-4 py-2 num">{date(s.last_success_at, true)}</td>
            <td className="px-4 py-2 text-right num">{count(s.records_total)}</td>
            <td className="px-4 py-2 text-right">{s.enabled && s.key !== "synthetic" && <Button size="sm" variant="outline" onClick={() => run(s.key)}><Play className="h-3.5 w-3.5" /> Run now</Button>}</td>
          </tr>
        ))}</tbody>
      </table>
    </div>
  );
}

function Runs() {
  const { data, reload } = useApi<any[]>("/api/admin/ingestion-runs");
  const [errors, setErrors] = React.useState<any[] | null>(null);
  return (
    <div>
      <Button size="sm" variant="outline" onClick={reload} className="mb-2">Refresh</Button>
      <div className="overflow-x-auto rounded-lg border bg-card"><table className="w-full min-w-[900px] text-sm">
        <thead className="bg-muted/60 text-left text-xs uppercase text-muted-foreground"><tr><th className="px-3 py-2">#</th><th className="px-3 py-2">Connector</th><th className="px-3 py-2">Started</th><th className="px-3 py-2">Status</th><th className="px-3 py-2 text-right">Fetched</th><th className="px-3 py-2 text-right">New</th><th className="px-3 py-2 text-right">Updated</th><th className="px-3 py-2 text-right">Dupes</th><th className="px-3 py-2 text-right">Failed</th><th /></tr></thead>
        <tbody>{data?.map((r) => (
          <tr key={r.id} className="border-t"><td className="px-3 py-2 text-muted-foreground">{r.id}</td><td className="px-3 py-2">{r.connector}</td><td className="px-3 py-2 num">{date(r.started_at, true)}</td>
            <td className="px-3 py-2"><Badge tone={r.status === "success" ? "green" : r.status === "partial" ? "amber" : r.status === "running" ? "blue" : "red"}>{r.status}</Badge></td>
            {["fetched", "inserted", "updated", "duplicates", "failed"].map((k) => <td key={k} className="px-3 py-2 text-right num">{r[k]}</td>)}
            <td className="px-3 py-2 text-right">{r.failed > 0 && <Button size="sm" variant="ghost" onClick={() => api<any[]>(`/api/admin/ingestion-runs/${r.id}/errors`).then(setErrors)}>Errors</Button>}</td></tr>
        ))}</tbody>
      </table></div>
      <Dialog open={!!errors} onOpenChange={(o) => !o && setErrors(null)} title="Ingestion errors" wide>
        <ul className="space-y-2 text-sm">{errors?.map((e) => <li key={e.id} className="rounded border p-2"><Badge>{e.stage}</Badge> <span className="font-mono text-xs">{e.source_record_id}</span><div className="mt-1">{e.error}</div></li>)}</ul>
      </Dialog>
    </div>
  );
}

function Users() {
  const toast = useToast();
  const { data, reload } = useApi<any[]>("/api/admin/users");
  const patch = (id: number, body: any) => api(`/api/admin/users/${id}`, { method: "PATCH", body }).then(reload).catch((e) => toast(errorText(e), "error"));
  return (
    <div className="overflow-x-auto rounded-lg border bg-card"><table className="w-full min-w-[800px] text-sm">
      <thead className="bg-muted/60 text-left text-xs uppercase text-muted-foreground"><tr><th className="px-4 py-2">User</th><th className="px-4 py-2">Workspaces</th><th className="px-4 py-2">Joined</th><th className="px-4 py-2">Last login</th><th /></tr></thead>
      <tbody>{data?.map((u) => (
        <tr key={u.id} className="border-t"><td className="px-4 py-2"><div className="font-medium">{u.email}</div><div className="text-xs text-muted-foreground">{u.full_name}{u.is_platform_admin && " · admin"}{!u.is_active && " · disabled"}</div></td>
          <td className="px-4 py-2 text-[13px]">{u.workspaces.map((w: any) => `${w.name} (${w.role}, ${w.plan})`).join("; ")}</td>
          <td className="px-4 py-2 num">{date(u.created_at)}</td><td className="px-4 py-2 num">{date(u.last_login_at, true)}</td>
          <td className="px-4 py-2 text-right"><Button size="sm" variant="ghost" onClick={() => patch(u.id, { is_active: !u.is_active })}>{u.is_active ? "Disable" : "Enable"}</Button></td></tr>
      ))}</tbody>
    </table></div>
  );
}

function Plans() {
  const toast = useToast();
  const { data, reload } = useApi<any[]>("/api/admin/plans");
  const [edits, setEdits] = React.useState<Record<string, Record<string, string>>>({});
  const save = async (code: string) => {
    const limits = Object.fromEntries(Object.entries(edits[code] || {}).map(([k, v]) => [k, v === "" ? null : Number(v)]));
    try { await api(`/api/admin/plans/${code}`, { method: "PATCH", body: { limits } }); toast("Limits saved"); setEdits((e) => ({ ...e, [code]: {} })); reload(); }
    catch (e) { toast(errorText(e), "error"); }
  };
  if (!data) return <Skeleton className="h-40" />;
  const feats = data[0]?.features || [];
  return (
    <Card>
      <CardHeader title="Plan limits" subtitle="Stored in the database (plan_features). Empty = unlimited, 0 = not included." />
      <div className="overflow-x-auto"><table className="w-full min-w-[760px] text-sm">
        <thead className="text-left text-xs uppercase text-muted-foreground"><tr><th className="px-4 py-2">Feature</th>{data.map((p) => <th key={p.code} className="px-4 py-2">{p.name}</th>)}</tr></thead>
        <tbody>{feats.map((f: any) => (
          <tr key={f.feature} className="border-t"><td className="px-4 py-2">{f.label}<div className="text-xs text-muted-foreground">per {f.period}</div></td>
            {data.map((p) => { const cur = p.features.find((x: any) => x.feature === f.feature); const v = edits[p.code]?.[f.feature] ?? (cur?.limit === null ? "" : String(cur?.limit ?? "")); return (
              <td key={p.code} className="px-4 py-2"><Input value={v} onChange={(e) => setEdits((x) => ({ ...x, [p.code]: { ...(x[p.code] || {}), [f.feature]: e.target.value } }))} className="h-8 w-24 text-[13px]" aria-label={`${p.name} ${f.label}`} /></td>
            ); })}</tr>
        ))}
          <tr className="border-t"><td />{data.map((p) => <td key={p.code} className="px-4 py-2"><Button size="sm" disabled={!Object.keys(edits[p.code] || {}).length} onClick={() => save(p.code)}>Save</Button></td>)}</tr>
        </tbody>
      </table></div>
    </Card>
  );
}

function Tools() {
  const toast = useToast();
  const { data: outbox } = useApi<any[]>("/api/admin/outbox");
  const [file, setFile] = React.useState<File | null>(null);
  const [portal, setPortal] = React.useState("ireps");
  const [busy, setBusy] = React.useState<string | null>(null);
  const doImport = async () => {
    if (!file) return;
    const form = new FormData();
    form.append("file", file);
    form.append("portal", portal);
    setBusy("import");
    try { const r = await api<any>("/api/admin/import", { form }); toast(`Import ${r.status}: ${r.message}`); } catch (e) { toast(errorText(e), "error"); } finally { setBusy(null); }
  };
  const job = async (name: string) => {
    setBusy(name);
    try { const r = await api<any>(name === "reindex" ? "/api/admin/reindex-embeddings?provider=ollama&limit=4000" : `/api/admin/jobs/${name}`, { method: "POST" }); toast(`${name}: ${JSON.stringify(r)}`); }
    catch (e) { toast(errorText(e), "error"); } finally { setBusy(null); }
  };
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card>
        <CardHeader title="Import tenders from portals that block automation" subtitle="IREPS, Maharashtra and other portals cannot be collected automatically. Search on the portal yourself, then upload the list you downloaded (CSV / Excel) or the saved results page (File → Save page as… → .html). Rows are stored as “unverified import”." />
        <CardBody className="space-y-3">
          <Input type="file" accept=".csv,.xlsx,.xls,.html,.htm" onChange={(e) => setFile(e.target.files?.[0] || null)} />
          <Select value={portal} onChange={(e) => setPortal(e.target.value)} aria-label="Portal" className="w-full">
            {[["ireps", "Indian Railways (IREPS)"], ["mahatenders", "Maharashtra e-Tendering"], ["cppp", "CPPP / eProcure"], ["etenders", "CPSE eTenders"], ["defproc", "Defence eProcurement"], ["gem", "GeM"], ["import", "Other / mixed"]].map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </Select>
          <p className="text-xs text-muted-foreground">Or drop files into <code>%LOCALAPPDATA%\Tenderlens\data\imports\&lt;portal&gt;\</code> (e.g. <code>imports\ireps\</code>) — they are imported automatically every 10 minutes and moved to <code>done\</code>.</p>
          <Button onClick={doImport} disabled={!file} loading={busy === "import"}><Upload className="h-4 w-4" /> Import</Button>
        </CardBody>
      </Card>
      <Card>
        <CardHeader title="Jobs" />
        <CardBody className="flex flex-wrap gap-2">
          <Button variant="outline" loading={busy === "daily_alerts"} onClick={() => job("daily_alerts")}>Send daily alerts now</Button>
          <Button variant="outline" loading={busy === "tracking"} onClick={() => job("tracking")}>Run deadline & status tracking</Button>
          <Button variant="outline" loading={busy === "reindex"} onClick={() => job("reindex")}>Re-embed tenders with Ollama</Button>
        </CardBody>
      </Card>
      <Card className="lg:col-span-2">
        <CardHeader title="Email outbox" subtitle="Emails are written here when SMTP is not configured." />
        <table className="w-full text-sm"><tbody>{outbox?.map((o) => <tr key={o.file} className="border-t"><td className="px-4 py-2">{o.to}</td><td className="px-4 py-2">{o.subject}</td><td className="px-4 py-2 text-xs text-muted-foreground">{o.file}</td></tr>)}</tbody></table>
        {!outbox?.length && <p className="px-4 py-4 text-sm text-muted-foreground">No emails yet.</p>}
      </Card>
    </div>
  );
}

export default function AdminPage() {
  const user = useRequireAuth();
  const { data: ov } = useApi<any>(user?.is_platform_admin ? "/api/admin/overview" : null, [user?.id]);
  if (!user) return null;
  if (!user.is_platform_admin) return <div className="page"><p className="text-sm text-muted-foreground">Admin access only.</p></div>;
  return (
    <div className="page">
      <h1 className="h1">Admin console</h1>
      {ov && (
        <div className="mt-4 grid grid-cols-2 gap-3 lg:grid-cols-6">
          <Kpi label="Users" value={count(ov.users)} /><Kpi label="Workspaces" value={count(ov.workspaces)} /><Kpi label="Tenders" value={count(ov.tenders)} sub={Object.entries(ov.data_origin).map(([k, v]) => `${k}: ${count(v as number)}`).join(" · ")} />
          <Kpi label="Buyers" value={count(ov.buyers)} /><Kpi label="Bidders" value={count(ov.bidders)} /><Kpi label="AI analyses" value={count(ov.analyses)} />
        </div>
      )}
      {ov?.scheduler?.length > 0 && <p className="mt-2 text-xs text-muted-foreground">Scheduler: {ov.scheduler.map((j: any) => `${j.id} → ${date(j.next_run, true)}`).join(" · ")}</p>}
      <Tabs defaultValue="sources" className="mt-6">
        <TabsList><TabsTrigger value="sources">Data sources</TabsTrigger><TabsTrigger value="runs">Ingestion runs</TabsTrigger><TabsTrigger value="users">Users</TabsTrigger><TabsTrigger value="plans">Plans & limits</TabsTrigger><TabsTrigger value="tools">Import & jobs</TabsTrigger></TabsList>
        <TabsContent value="sources" className="pt-4"><Sources /></TabsContent>
        <TabsContent value="runs" className="pt-4"><Runs /></TabsContent>
        <TabsContent value="users" className="pt-4"><Users /></TabsContent>
        <TabsContent value="plans" className="pt-4"><Plans /></TabsContent>
        <TabsContent value="tools" className="pt-4"><Tools /></TabsContent>
      </Tabs>
    </div>
  );
}
