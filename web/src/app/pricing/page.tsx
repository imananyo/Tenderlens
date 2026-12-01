"use client";

import { Check, CreditCard, Minus } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import * as React from "react";

import { Badge, Button, Card, Dialog, Field, Input, Skeleton, cn, useToast } from "@/components/ui";
import { api, errorText } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { date, groupIN } from "@/lib/format";
import { useApi } from "@/lib/use-api";

function limitText(f: any) {
  if (f.limit === null) return "Unlimited";
  if (f.limit === 0) return null;
  if (f.feature === "global_tenders") return "Included";
  return `${groupIN(f.limit)}${f.period === "month" ? " / month" : ""}`;
}

export default function PricingPage() {
  const { user, reload } = useAuth();
  const router = useRouter();
  const toast = useToast();
  const { data: plans, loading } = useApi<any[]>("/api/billing/plans");
  const { data: ws, reload: reloadWs } = useApi<any>(user ? "/api/workspace" : null, [user?.id]);
  const { data: payments, reload: reloadPay } = useApi<any[]>(user ? "/api/billing/payments" : null, [user?.id]);
  const [years, setYears] = React.useState(1);
  const [order, setOrder] = React.useState<any>(null);
  const [card, setCard] = React.useState("4111 1111 1111 1111");
  const [busy, setBusy] = React.useState(false);
  const current = ws?.subscription?.plan;

  const buy = async (code: string) => {
    if (!user) { router.push("/signup"); return; }
    setBusy(true);
    try {
      const r = await api<any>("/api/billing/checkout", { body: { plan: code, years } });
      if (r.activated) { toast("Switched to Free"); reloadWs(); reload(); } else setOrder({ ...r, plan: code });
    } catch (e) { toast(errorText(e), "error"); } finally { setBusy(false); }
  };
  const pay = async () => {
    setBusy(true);
    try {
      const p = await api<any>("/api/billing/sandbox/pay", { body: { order_id: order.order_id, card_number: card } });
      const v = await api<any>("/api/billing/verify", { body: { order_id: order.order_id, payment_id: p.payment_id, signature: p.signature } });
      toast(`Upgraded to ${v.plan.replace("_", " ")} — valid until ${date(v.current_period_end)}`);
      setOrder(null); reloadWs(); reloadPay(); reload();
    } catch (e) { toast(errorText(e), "error"); reloadPay(); } finally { setBusy(false); }
  };

  const features = plans?.[plans.length - 1]?.features || [];
  return (
    <div className="page">
      <div className="text-center">
        <h1 className="h1">Plans for every bid team</h1>
        <p className="mt-2 text-sm text-muted-foreground">Prices in INR per year; GST at 18% shown separately. Limits are set per plan and enforced by usage meters.</p>
        <div className="mt-4 inline-flex rounded-md border bg-card p-0.5 text-sm" role="group" aria-label="Billing period">
          {[1, 2].map((y) => <button key={y} onClick={() => setYears(y)} className={cn("rounded px-3 py-1.5", years === y ? "bg-primary text-primary-foreground" : "text-muted-foreground")} aria-pressed={years === y}>{y} year{y > 1 ? "s" : ""}{y === 2 && " · save 20%"}</button>)}
        </div>
      </div>
      <div className="mt-6 grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        {loading && Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-96" />)}
        {plans?.map((p) => {
          const price = p.price_inr_year * years * (years === 2 ? 0.8 : 1);
          return (
            <Card key={p.code} className={cn("flex flex-col p-5", p.highlighted && "border-accent ring-1 ring-accent")}>
              <div className="flex items-center justify-between"><h2 className="text-lg font-semibold">{p.name}</h2>{p.highlighted && <Badge tone="blue">Most popular</Badge>}{current === p.code && <Badge tone="green">Current</Badge>}</div>
              <p className="mt-1 min-h-[40px] text-sm text-muted-foreground">{p.description}</p>
              <div className="mt-3"><span className="text-3xl font-semibold num">₹{groupIN(price)}</span><span className="text-sm text-muted-foreground"> / {years === 2 ? "2 years" : "year"}</span></div>
              <div className="text-xs text-muted-foreground num">{price ? `+ ₹${groupIN(price * p.gst_percent / 100)} GST = ₹${groupIN(price * (1 + p.gst_percent / 100))}` : "Free forever"}</div>
              <ul className="mt-4 flex-1 space-y-2 text-sm">
                {p.features.map((f: any) => { const t = limitText(f); return (
                  <li key={f.feature} className={cn("flex items-start gap-2", !t && "text-muted-foreground")}>{t ? <Check className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" /> : <Minus className="mt-0.5 h-4 w-4 shrink-0" />}<span>{f.label}{t && <span className="text-muted-foreground"> — {t}</span>}</span></li>
                ); })}
              </ul>
              <Button className="mt-5" variant={p.highlighted ? "accent" : "outline"} disabled={current === p.code} loading={busy} onClick={() => buy(p.code)}>{current === p.code ? "Current plan" : p.price_inr_year ? `Choose ${p.name}` : "Use Free"}</Button>
            </Card>
          );
        })}
      </div>
      <p className="mt-4 text-center text-xs text-muted-foreground">Need custom limits, SSO or a data feed? <Link href="/developers" className="link">API & integrations</Link>. Payments in this build use a sandbox gateway — no real money moves.</p>

      {user && payments && payments.length > 0 && (
        <Card className="mt-8">
          <div className="border-b px-4 py-3 font-semibold">Payment history</div>
          <table className="w-full text-sm"><tbody>{payments.map((p) => <tr key={p.id} className="border-t"><td className="px-4 py-2 num">{date(p.created_at, true)}</td><td className="px-4 py-2 font-mono text-xs">{p.order_id}</td><td className="px-4 py-2 num">₹{groupIN(p.amount_inr)}</td><td className="px-4 py-2"><Badge tone={p.status === "paid" ? "green" : p.status === "failed" ? "red" : "amber"}>{p.status}</Badge></td><td className="px-4 py-2 text-muted-foreground">{p.gateway}</td></tr>)}</tbody></table>
        </Card>
      )}

      <Dialog open={!!order} onOpenChange={(o) => !o && setOrder(null)} title="Sandbox checkout" description={order ? `Order ${order.order_id} · ₹${groupIN(order.amount_inr)} incl. GST` : ""}>
        <div className="rounded-md bg-amber-50 px-3 py-2 text-xs text-amber-900 dark:bg-amber-950 dark:text-amber-200">Test mode. Use 4111 1111 1111 1111 to succeed or 4000 0000 0000 0002 to see a decline.</div>
        <div className="mt-3 space-y-3">
          <Field label="Card number"><Input value={card} onChange={(e) => setCard(e.target.value)} inputMode="numeric" /></Field>
          <div className="grid grid-cols-2 gap-3"><Field label="Expiry"><Input defaultValue="12/30" /></Field><Field label="CVV"><Input defaultValue="123" /></Field></div>
        </div>
        <Button className="mt-4 w-full" onClick={pay} loading={busy}><CreditCard className="h-4 w-4" /> Pay ₹{order ? groupIN(order.amount_inr) : ""}</Button>
      </Dialog>
      {features.length === 0 && null}
    </div>
  );
}
