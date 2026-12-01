"use client";

import { BarChart3, Bell, Bot, Building2, FileSearch, Globe2, Package, Trophy, Users } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import * as React from "react";

import { SearchBox } from "@/components/search-box";
import { Badge, Button, Card, Skeleton, cn } from "@/components/ui";
import { count } from "@/lib/format";
import { useApi } from "@/lib/use-api";

const EXAMPLES = [
  ["Keyword", "solar panels"],
  ["State + work", "road construction in Maharashtra"],
  ["Value", "construction > 10 cr"],
  ["Negative", "cctv -maintenance"],
  ["Closing", "laptops closing in next 15 days"],
];

const FEATURES = [
  { icon: FileSearch, title: "AI document analysis", text: "Upload the NIT, RFP, BOQ and corrigenda. Get eligibility, documents, scope and risks — every line cited to its page.", href: "/analysis" },
  { icon: Trophy, title: "Results & L1 prices", text: "Every bidder, rank, quoted price and qualification status, with item-wise BOQ comparison.", href: "/results" },
  { icon: Users, title: "Competitor intelligence", text: "Win/loss record, buyers, rivals and historical L1 pricing — with sample sizes, never guesswork.", href: "/companies" },
  { icon: BarChart3, title: "Market analytics", text: "Market size, who buys, who wins and at what price — for any product, buyer or state.", href: "/analytics" },
  { icon: Building2, title: "Buyer profiles", text: "Each department's procurement history, suppliers, states and open tenders.", href: "/buyers" },
  { icon: Package, title: "Product & brand demand", text: "Government demand, unit-price history and approved-make mentions for any product.", href: "/products" },
  { icon: Bell, title: "Alerts & tracking", text: "Daily Excel digests, instant matches, deadline reminders and status changes.", href: "/alerts" },
  { icon: Bot, title: "Tender assistant", text: "Ask in plain English. Answers come from database queries, with links to every tender.", href: "/assistant" },
  { icon: Globe2, title: "Global tenders", text: "World Bank notices today; more multilateral sources as their access is verified.", href: "/global" },
];

export default function Home() {
  const router = useRouter();
  const [mode, setMode] = React.useState<"tenders" | "results" | "companies">("tenders");
  const { data: stats, loading } = useApi<any>("/api/tenders/stats");
  const target = mode === "tenders" ? "/tenders" : mode === "results" ? "/results" : "/companies";

  return (
    <div>
      <section className="border-b bg-gradient-to-b from-navy-50 to-background dark:from-[#0f1a30]">
        <div className="mx-auto max-w-[1100px] px-4 pb-12 pt-12 text-center md:pt-16">
          <h1 className="text-3xl font-semibold tracking-tight text-primary md:text-[42px] md:leading-[1.15]">Find, qualify and win government tenders</h1>
          <p className="mx-auto mt-3 max-w-2xl text-[15px] text-muted-foreground md:text-base">
            Search Indian procurement, read tender documents with AI, and see who wins at what price — with every figure traced to its source.
          </p>
          <div className="mx-auto mt-7 max-w-3xl text-left">
            <div className="mb-2 inline-flex rounded-md border bg-card p-0.5 text-sm shadow-sm" role="tablist" aria-label="Search in">
              {(["tenders", "results", "companies"] as const).map((m) => (
                <button key={m} role="tab" aria-selected={mode === m} onClick={() => setMode(m)} className={cn("rounded px-3 py-1.5 capitalize", mode === m ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground")}>
                  {m === "companies" ? "Competitors" : m}
                </button>
              ))}
            </div>
            <SearchBox size="lg" target={target} placeholder={mode === "companies" ? "Search a company by name or GSTIN…" : undefined} />
            <div className="mt-3 flex flex-wrap items-center gap-1.5 text-[13px]">
              <span className="text-muted-foreground">Try:</span>
              {EXAMPLES.map(([k, v]) => (
                <button key={v} onClick={() => router.push(`${target}?q=${encodeURIComponent(v)}`)} className="rounded-full border bg-card px-2.5 py-1 hover:border-accent hover:text-accent">
                  <span className="text-muted-foreground">{k}:</span> {v}
                </button>
              ))}
            </div>
          </div>
          <div className="mx-auto mt-8 grid max-w-3xl grid-cols-2 gap-3 md:grid-cols-4">
            {[["Open tenders", stats?.active], ["Closing in 7 days", stats?.closing_7d], ["Live data sources", stats?.freshness?.filter((f: any) => f.connector !== "synthetic" && f.last_success_at).length], ["Published in 24 h", stats?.published_today]].map(([label, v]) => (
              <Card key={label as string} className="px-3 py-3 text-left">
                <div className="text-[11.5px] uppercase tracking-wide text-muted-foreground">{label}</div>
                {loading ? <Skeleton className="mt-1.5 h-6 w-16" /> : <div className="mt-0.5 text-xl font-semibold num">{count(v as number)}</div>}
              </Card>
            ))}
          </div>
          {stats?.by_origin?.synthetic ? (
            <p className="mt-4 text-xs text-muted-foreground">
              <Badge tone="violet">Demo data</Badge> This installation includes {count(stats.by_origin.synthetic)} fictional demonstration tenders alongside {count((stats.by_origin.verified || 0) + (stats.by_origin.unverified_import || 0))} real or imported records. <Link href="/sources" className="link">About our data</Link>
            </p>
          ) : null}
        </div>
      </section>

      <section className="page">
        <h2 className="h2">Everything you need before you bid</h2>
        <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {FEATURES.map((f) => (
            <Link key={f.title} href={f.href}>
              <Card className="h-full p-4 transition-shadow hover:shadow-md">
                <f.icon className="h-5 w-5 text-accent" aria-hidden />
                <div className="mt-2 font-semibold">{f.title}</div>
                <p className="mt-1 text-sm text-muted-foreground">{f.text}</p>
              </Card>
            </Link>
          ))}
        </div>

        <div className="mt-10 grid gap-6 lg:grid-cols-3">
          <div>
            <h2 className="h2">Open tenders by state</h2>
            <div className="mt-3 flex flex-wrap gap-1.5">
              {(stats?.states || []).slice(0, 18).map((s: any) => (
                <Link key={s.state} href={`/tenders?q=${encodeURIComponent("in " + s.state)}`} className="rounded-md border bg-card px-2.5 py-1.5 text-sm hover:border-accent">
                  {s.state} <span className="text-muted-foreground num">{count(s.count)}</span>
                </Link>
              ))}
            </div>
          </div>
          <div>
            <h2 className="h2">By category</h2>
            <div className="mt-3 flex flex-wrap gap-1.5">
              {(stats?.categories || []).slice(0, 18).map((c: any) => (
                <Link key={c.name} href={`/tenders?category=${encodeURIComponent(c.name)}`} className="rounded-md border bg-card px-2.5 py-1.5 text-sm hover:border-accent">
                  {c.name} <span className="text-muted-foreground num">{count(c.count)}</span>
                </Link>
              ))}
            </div>
          </div>
          <div>
            <h2 className="h2">By portal</h2>
            <div className="mt-3 flex flex-wrap gap-1.5">
              {(stats?.portals || []).filter((p: any) => p.count > 0).slice(0, 18).map((p: any) => (
                <Link key={p.code} href={`/tenders?portal=${p.code}`} className="rounded-md border bg-card px-2.5 py-1.5 text-sm hover:border-accent">
                  {p.name.replace(/\s*\(.+\)/, "")} <span className="text-muted-foreground num">{count(p.count)}</span>
                </Link>
              ))}
            </div>
          </div>
        </div>
        <div className="mt-10 rounded-lg border bg-card p-6 text-center">
          <h2 className="h2">Free to start</h2>
          <p className="mt-1 text-sm text-muted-foreground">Search, alerts and two AI document analyses a month on the Free plan.</p>
          <div className="mt-4 flex justify-center gap-2"><Button asChild><Link href="/signup">Create free account</Link></Button><Button asChild variant="outline"><Link href="/pricing">See plans</Link></Button></div>
        </div>
      </section>
    </div>
  );
}
