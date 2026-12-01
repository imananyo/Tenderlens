"use client";

import { Bell, Bookmark, FileSearch, Sparkles } from "lucide-react";
import Link from "next/link";

import { Kpi } from "@/components/charts";
import { ClosingChip, TenderRowsTable } from "@/components/tender";
import { Badge, Button, Card, CardBody, CardHeader, Empty, Skeleton } from "@/components/ui";
import { useAuth, useRequireAuth } from "@/lib/auth";
import { count, date, inr } from "@/lib/format";
import { useApi } from "@/lib/use-api";

export default function Dashboard() {
  const user = useRequireAuth();
  const { user: u } = useAuth();
  const { data: d, loading } = useApi<any>(user ? "/api/dashboard" : null, [user?.id]);
  const { data: ws } = useApi<any>(user ? "/api/workspace" : null, [user?.id]);
  const { data: searches } = useApi<any[]>(user ? "/api/saved/searches" : null, [user?.id]);
  if (!user) return null;
  return (
    <div className="page">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div><h1 className="h1">Welcome back{u?.full_name ? `, ${u.full_name.split(" ")[0]}` : ""}</h1><p className="mt-1 text-sm text-muted-foreground">{ws?.name} · {ws?.subscription?.plan_name} plan</p></div>
        <div className="flex gap-2"><Button asChild variant="outline"><Link href="/tenders">Search tenders</Link></Button><Button asChild variant="accent"><Link href="/analysis"><Sparkles className="h-4 w-4" /> Analyse a tender</Link></Button></div>
      </div>
      {d && !d.profile_complete && (
        <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-blue-200 bg-blue-50 px-4 py-3 text-sm dark:border-blue-900 dark:bg-blue-950">
          <span>Complete your company profile to get eligibility verdicts and recommended tenders.</span>
          <Button asChild size="sm"><Link href="/settings?tab=company">Complete profile</Link></Button>
        </div>
      )}
      {loading && <div className="mt-5 grid gap-3 md:grid-cols-4">{Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-24" />)}</div>}
      {d && (
        <>
          <div className="mt-5 grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Kpi label="Saved tenders" value={count(d.saved_count)} sub={Object.entries(d.pipeline).map(([k, v]) => `${v} ${k}`).join(" · ") || "Save tenders to track them"} />
            <Kpi label="Upcoming deadlines" value={count(d.upcoming_deadlines.length)} sub="among saved tenders" />
            <Kpi label="Alerts" value={count(d.alerts.active)} sub={`${d.alerts.total} total`} />
            <Kpi label="Open tenders in system" value={count(d.active_tenders)} />
          </div>
          <div className="mt-5 grid gap-5 lg:grid-cols-[1fr_380px]">
            <div className="space-y-5">
              <Card>
                <CardHeader title="Upcoming deadlines" action={<Link href="/saved" className="text-sm text-accent">All saved →</Link>} />
                <CardBody className="divide-y p-0">
                  {d.upcoming_deadlines.length ? d.upcoming_deadlines.map((x: any) => (
                    <Link key={x.saved_id} href={`/tenders/${x.tender.id}`} className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 text-sm hover:bg-muted/50">
                      <span className="line-clamp-1 min-w-0 flex-1">{x.tender.title}</span><span className="text-muted-foreground num">{inr(x.tender.estimated_value)}</span><ClosingChip iso={x.tender.closing_date} />
                    </Link>
                  )) : <div className="p-4"><Empty icon={<Bookmark className="h-5 w-5" />} title="No saved tenders closing soon" /></div>}
                </CardBody>
              </Card>
              <div>
                <h2 className="mb-2 font-semibold">Recommended for your profile</h2>
                {d.recommended.length ? <TenderRowsTable items={d.recommended} /> : <Empty title="Add keywords, categories or states to your company profile to see recommendations" action={<Button asChild variant="outline" size="sm"><Link href="/settings?tab=company">Edit profile</Link></Button>} />}
              </div>
            </div>
            <div className="space-y-5">
              <Card>
                <CardHeader title="Recent analyses" action={<Link href="/analysis" className="text-sm text-accent">All →</Link>} />
                <CardBody className="space-y-2">
                  {d.recent_reports.length ? d.recent_reports.map((r: any) => <Link key={r.id} href={`/analysis/${r.id}`} className="flex items-center justify-between gap-2 text-sm hover:text-accent"><span className="line-clamp-1"><FileSearch className="mr-1.5 inline h-4 w-4 text-muted-foreground" />{r.title}</span>{r.readiness && <Badge>{r.readiness}</Badge>}</Link>) : <p className="text-sm text-muted-foreground">No analyses yet.</p>}
                </CardBody>
              </Card>
              <Card>
                <CardHeader title="Saved searches" />
                <CardBody className="space-y-1.5">
                  {searches?.length ? searches.slice(0, 8).map((s) => <Link key={s.id} href={`${s.query.path || "/tenders"}?q=${encodeURIComponent(s.query.q || "")}`} className="block text-sm hover:text-accent">{s.name}</Link>) : <p className="text-sm text-muted-foreground">Save a search from the search page.</p>}
                </CardBody>
              </Card>
              <Card>
                <CardHeader title="Latest notifications" action={<Link href="/alerts" className="text-sm text-accent"><Bell className="inline h-4 w-4" /></Link>} />
                <CardBody className="space-y-2">
                  {d.notifications.length ? d.notifications.map((n: any) => <Link key={n.id} href={n.link || "#"} className="block text-sm hover:text-accent"><div className="line-clamp-1">{n.title}</div><div className="text-[11px] text-muted-foreground">{date(n.created_at, true)}</div></Link>) : <p className="text-sm text-muted-foreground">No notifications yet.</p>}
                </CardBody>
              </Card>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
