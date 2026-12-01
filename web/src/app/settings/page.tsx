"use client";

import { Copy, KeyRound, Trash2, UserPlus } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import * as React from "react";
import { Suspense } from "react";

import { Badge, Button, Card, CardBody, CardHeader, Checkbox, Dialog, Field, Input, Select, Skeleton, Tabs, TabsContent, TabsList, TabsTrigger, useToast } from "@/components/ui";
import { api, errorText } from "@/lib/api";
import { useAuth, useRequireAuth } from "@/lib/auth";
import { date, groupIN } from "@/lib/format";
import { useApi } from "@/lib/use-api";

const DOCS = [["company_registration", "Company registration / incorporation"], ["gst", "GST certificate"], ["pan", "PAN card"], ["financials", "Audited financial statements (3 years)"],
  ["itr", "Income tax returns"], ["experience_certs", "Experience / completion certificates"], ["emd_proof", "EMD instrument / exemption proof"], ["msme", "Udyam / MSME certificate"],
  ["technical_docs", "Technical documents & datasheets"], ["oem_auth", "OEM authorisation"], ["poa", "Power of attorney / board resolution"], ["affidavit", "Affidavits & undertakings"],
  ["bank_solvency", "Bank solvency certificate"], ["labour", "Labour / EPF / ESIC registrations"]];

const lakh = (v: number | null | undefined) => (v ? String(v / 1e5) : "");
const fromLakh = (s: string) => (s ? Number(s) * 1e5 : null);
const list = (s: string) => s.split(",").map((x) => x.trim()).filter(Boolean);

function CompanyProfile() {
  const toast = useToast();
  const { data: p, loading } = useApi<any>("/api/workspace/company-profile");
  const [f, setF] = React.useState<any>(null);
  React.useEffect(() => {
    if (p) setF({ ...p, annual: lakh(p.annual_turnover_inr), avg3: lakh(p.avg_turnover_3y_inr), nw: lakh(p.net_worth_inr), sim: lakh(p.largest_similar_work_inr),
      certs: (p.certifications || []).join(", "), regs: (p.registrations || []).join(", "), kw: (p.keywords || []).join(", "), cats: (p.categories || []).join(", "), sts: (p.states || []).join(", ") });
  }, [p]);
  if (loading || !f) return <Skeleton className="h-96" />;
  const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement>) => setF((x: any) => ({ ...x, [k]: e.target.value }));
  const save = async () => {
    try {
      await api("/api/workspace/company-profile", { method: "PUT", body: {
        legal_name: f.legal_name, gstin: f.gstin || null, pan: f.pan || null, msme_udyam: f.msme_udyam || null, is_msme: !!f.is_msme, is_startup: !!f.is_startup,
        incorporation_year: f.incorporation_year ? Number(f.incorporation_year) : null, annual_turnover_inr: fromLakh(f.annual), avg_turnover_3y_inr: fromLakh(f.avg3),
        net_worth_inr: fromLakh(f.nw), largest_similar_work_inr: fromLakh(f.sim), years_experience: f.years_experience ? Number(f.years_experience) : null,
        certifications: list(f.certs), registrations: list(f.regs), keywords: list(f.kw), categories: list(f.cats), states: list(f.sts), available_documents: f.available_documents || [],
      } });
      toast("Company profile saved — eligibility checks will use it");
    } catch (e) { toast(errorText(e), "error"); }
  };
  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <Card>
        <CardHeader title="Company facts" subtitle="Used for bid-readiness checks. Amounts in ₹ lakh." />
        <CardBody className="grid gap-3 sm:grid-cols-2">
          <Field label="Legal name" className="sm:col-span-2"><Input value={f.legal_name || ""} onChange={set("legal_name")} /></Field>
          <Field label="GSTIN"><Input value={f.gstin || ""} onChange={set("gstin")} /></Field>
          <Field label="PAN"><Input value={f.pan || ""} onChange={set("pan")} /></Field>
          <Field label="Udyam number"><Input value={f.msme_udyam || ""} onChange={set("msme_udyam")} /></Field>
          <Field label="Year of incorporation"><Input inputMode="numeric" value={f.incorporation_year || ""} onChange={set("incorporation_year")} /></Field>
          <Field label="Turnover, latest FY (₹ lakh)"><Input inputMode="decimal" value={f.annual} onChange={set("annual")} /></Field>
          <Field label="Average turnover, last 3 FY (₹ lakh)"><Input inputMode="decimal" value={f.avg3} onChange={set("avg3")} /></Field>
          <Field label="Net worth (₹ lakh)"><Input inputMode="decimal" value={f.nw} onChange={set("nw")} /></Field>
          <Field label="Largest similar work completed (₹ lakh)"><Input inputMode="decimal" value={f.sim} onChange={set("sim")} /></Field>
          <Field label="Years of experience"><Input inputMode="numeric" value={f.years_experience || ""} onChange={set("years_experience")} /></Field>
          <div className="flex items-end gap-4 pb-2"><Checkbox label="MSME" checked={!!f.is_msme} onChange={(v) => setF((x: any) => ({ ...x, is_msme: v }))} /><Checkbox label="DPIIT startup" checked={!!f.is_startup} onChange={(v) => setF((x: any) => ({ ...x, is_startup: v }))} /></div>
          <Field label="Certifications" hint="Comma-separated, e.g. ISO 9001:2015, BIS, CMMI Level 3" className="sm:col-span-2"><Input value={f.certs} onChange={set("certs")} /></Field>
          <Field label="Registrations & licences" hint="e.g. Class A contractor (PWD), Electrical contractor licence, EPF, ESIC" className="sm:col-span-2"><Input value={f.regs} onChange={set("regs")} /></Field>
        </CardBody>
      </Card>
      <div className="space-y-5">
        <Card>
          <CardHeader title="Documents you have ready" subtitle="Ticked documents count as available in compliance checklists." />
          <CardBody className="grid gap-2 sm:grid-cols-2">
            {DOCS.map(([k, l]) => <Checkbox key={k} label={l} checked={(f.available_documents || []).includes(k)} onChange={(v) => setF((x: any) => ({ ...x, available_documents: v ? [...(x.available_documents || []), k] : (x.available_documents || []).filter((d: string) => d !== k) }))} />)}
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="What you bid for" subtitle="Drives recommended tenders on your dashboard." />
          <CardBody className="space-y-3">
            <Field label="Keywords"><Input value={f.kw} onChange={set("kw")} placeholder="road, bituminous, culvert" /></Field>
            <Field label="Categories"><Input value={f.cats} onChange={set("cats")} placeholder="Road Construction, Bridge and Culvert Works" /></Field>
            <Field label="States"><Input value={f.sts} onChange={set("sts")} placeholder="West Bengal, Odisha" /></Field>
          </CardBody>
        </Card>
        <Button onClick={save} size="lg">Save company profile</Button>
      </div>
    </div>
  );
}

function Team() {
  const toast = useToast();
  const { data: members, reload } = useApi<any[]>("/api/workspace/members");
  const [open, setOpen] = React.useState(false);
  const [form, setForm] = React.useState({ email: "", full_name: "", role: "analyst" });
  const [temp, setTemp] = React.useState<string | null>(null);
  const add = async () => {
    try { const r = await api<any>("/api/workspace/members", { body: form }); setTemp(r.temporary_password); reload(); if (!r.temporary_password) setOpen(false); toast("Member added"); }
    catch (e) { toast(errorText(e), "error"); }
  };
  return (
    <Card>
      <CardHeader title="Team members" subtitle="Owner and admins manage members, billing and API keys; analysts work with data; viewers read only." action={<Button size="sm" onClick={() => { setTemp(null); setOpen(true); }}><UserPlus className="h-4 w-4" /> Add member</Button>} />
      <table className="w-full text-sm"><tbody>{members?.map((m) => (
        <tr key={m.id} className="border-t"><td className="px-4 py-2"><div className="font-medium">{m.full_name || m.email}</div><div className="text-xs text-muted-foreground">{m.email}</div></td>
          <td className="px-4 py-2">{m.role === "owner" ? <Badge tone="blue">Owner</Badge> : (
            <Select value={m.role} onChange={(e) => api(`/api/workspace/members/${m.id}`, { method: "PATCH", body: { role: e.target.value } }).then(reload).catch((er) => toast(errorText(er), "error"))} className="h-8 text-[13px]" aria-label="Role">
              <option value="admin">Admin</option><option value="analyst">Analyst</option><option value="viewer">Viewer</option></Select>)}</td>
          <td className="px-4 py-2 text-right">{m.role !== "owner" && <Button size="sm" variant="ghost" onClick={() => api(`/api/workspace/members/${m.id}`, { method: "DELETE" }).then(reload).catch((er) => toast(errorText(er), "error"))} aria-label="Remove member"><Trash2 className="h-4 w-4" /></Button>}</td></tr>
      ))}</tbody></table>
      <Dialog open={open} onOpenChange={setOpen} title="Add a team member">
        {temp ? (
          <div className="space-y-3 text-sm"><p>Account created. Share this temporary password securely; they should change it after signing in.</p><code className="block rounded bg-muted px-3 py-2 font-mono">{temp}</code><Button onClick={() => setOpen(false)}>Done</Button></div>
        ) : (
          <div className="space-y-3">
            <Field label="Email"><Input type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></Field>
            <Field label="Name"><Input value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} /></Field>
            <Field label="Role"><Select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })} className="w-full"><option value="admin">Admin</option><option value="analyst">Analyst</option><option value="viewer">Viewer</option></Select></Field>
            <Button onClick={add}>Add member</Button>
          </div>
        )}
      </Dialog>
    </Card>
  );
}

function ApiKeys() {
  const toast = useToast();
  const { data: keys, reload } = useApi<any[]>("/api/workspace/api-keys");
  const [name, setName] = React.useState("");
  const [created, setCreated] = React.useState<string | null>(null);
  const create = async () => {
    try { const r = await api<any>("/api/workspace/api-keys", { body: { name: name || "Integration" } }); setCreated(r.key); setName(""); reload(); }
    catch (e) { toast(errorText(e), "error"); }
  };
  return (
    <Card>
      <CardHeader title="API keys" subtitle="Read-only access to /api/v1/tenders for your systems. Send the key as the X-API-Key header." />
      <CardBody className="space-y-3">
        <div className="flex gap-2"><Input value={name} onChange={(e) => setName(e.target.value)} placeholder="Key name, e.g. ERP sync" /><Button onClick={create}><KeyRound className="h-4 w-4" /> Create key</Button></div>
        {created && <div className="rounded-md border border-amber-200 bg-amber-50 p-3 text-sm dark:border-amber-900 dark:bg-amber-950">Copy this key now — it won't be shown again:<div className="mt-1 flex items-center gap-2"><code className="break-all font-mono text-xs">{created}</code><button onClick={() => navigator.clipboard.writeText(created).then(() => toast("Copied"))} aria-label="Copy key"><Copy className="h-4 w-4" /></button></div></div>}
        <table className="w-full text-sm"><tbody>{keys?.map((k) => <tr key={k.id} className="border-t"><td className="py-2">{k.name}</td><td className="py-2 font-mono text-xs">{k.prefix}…</td><td className="py-2 text-xs text-muted-foreground">last used {date(k.last_used_at, true)}</td><td className="py-2 text-right">{k.revoked ? <Badge tone="red">Revoked</Badge> : <Button size="sm" variant="ghost" onClick={() => api(`/api/workspace/api-keys/${k.id}`, { method: "DELETE" }).then(reload)}>Revoke</Button>}</td></tr>)}</tbody></table>
      </CardBody>
    </Card>
  );
}

function Usage() {
  const { data } = useApi<any>("/api/workspace/usage");
  if (!data) return <Skeleton className="h-40" />;
  return (
    <Card>
      <CardHeader title={`Usage this month — ${data.plan.name} plan`} action={<Button asChild size="sm" variant="outline"><a href="/pricing">Change plan</a></Button>} />
      <CardBody className="grid gap-4 sm:grid-cols-2">
        {data.features.map((f: any) => {
          const pctUsed = f.limit ? Math.min(100, ((f.used || 0) / f.limit) * 100) : 0;
          return (
            <div key={f.feature}>
              <div className="flex justify-between text-sm"><span>{f.label}</span><span className="text-muted-foreground num">{f.period === "month" ? `${groupIN(f.used || 0)} / ` : ""}{f.limit === null ? "Unlimited" : f.limit === 0 ? "Not included" : groupIN(f.limit)}</span></div>
              {f.period === "month" && f.limit ? <div className="mt-1 h-1.5 rounded-full bg-muted"><div className="h-1.5 rounded-full" style={{ width: `${pctUsed}%`, background: pctUsed > 85 ? "#dc3c3d" : "var(--series-1)" }} /></div> : null}
            </div>
          );
        })}
      </CardBody>
    </Card>
  );
}

function Account() {
  const toast = useToast();
  const { user, reload } = useAuth();
  const [name, setName] = React.useState(user?.full_name || "");
  const [cur, setCur] = React.useState("");
  const [next, setNext] = React.useState("");
  const save = async () => {
    try { await api("/api/auth/me", { method: "PATCH", body: { full_name: name, ...(next ? { current_password: cur, new_password: next } : {}) } }); toast("Account updated"); setCur(""); setNext(""); reload(); }
    catch (e) { toast(errorText(e), "error"); }
  };
  return (
    <Card className="max-w-xl">
      <CardHeader title="Your account" subtitle={user?.email} />
      <CardBody className="space-y-3">
        <Field label="Full name"><Input value={name} onChange={(e) => setName(e.target.value)} /></Field>
        <Field label="Current password"><Input type="password" value={cur} onChange={(e) => setCur(e.target.value)} autoComplete="current-password" /></Field>
        <Field label="New password"><Input type="password" value={next} onChange={(e) => setNext(e.target.value)} autoComplete="new-password" /></Field>
        <Button onClick={save}>Save</Button>
      </CardBody>
    </Card>
  );
}

function Inner() {
  const user = useRequireAuth();
  const sp = useSearchParams();
  const router = useRouter();
  const tab = sp.get("tab") || "company";
  if (!user) return null;
  return (
    <div className="page">
      <h1 className="h1">Settings</h1>
      {sp.get("welcome") && <p className="mt-2 rounded-md bg-blue-50 px-3 py-2 text-sm dark:bg-blue-950">Welcome! Add your company facts so Tenderlens can tell you which tenders you qualify for.</p>}
      <Tabs value={tab} onValueChange={(v) => router.replace(`/settings?tab=${v}`)} className="mt-4">
        <TabsList><TabsTrigger value="company">Company profile</TabsTrigger><TabsTrigger value="team">Team</TabsTrigger><TabsTrigger value="usage">Plan & usage</TabsTrigger><TabsTrigger value="api">API keys</TabsTrigger><TabsTrigger value="account">Account</TabsTrigger></TabsList>
        <TabsContent value="company" className="pt-4"><CompanyProfile /></TabsContent>
        <TabsContent value="team" className="pt-4"><Team /></TabsContent>
        <TabsContent value="usage" className="pt-4"><Usage /></TabsContent>
        <TabsContent value="api" className="pt-4"><ApiKeys /></TabsContent>
        <TabsContent value="account" className="pt-4"><Account /></TabsContent>
      </Tabs>
    </div>
  );
}

export default function SettingsPage() {
  return <Suspense><Inner /></Suspense>;
}
