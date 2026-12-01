"use client";

import { Badge, Card, CardBody, CardHeader, Skeleton } from "@/components/ui";
import { count, date } from "@/lib/format";
import { useApi } from "@/lib/use-api";

export default function SourcesPage() {
  const { data } = useApi<any>("/api/tenders/stats");
  return (
    <div className="page max-w-4xl">
      <h1 className="h1">Where our data comes from</h1>
      <div className="mt-4 space-y-4 text-sm leading-relaxed">
        <Card>
          <CardHeader title="Two kinds of records" />
          <CardBody className="space-y-2">
            <p><Badge tone="blue">Verified source</Badge> Ingested automatically from an official public API or feed. Each record links to its official source and shows when it was last checked.</p>
            <p><Badge tone="amber">Unverified import</Badge> Loaded from a file (for example a list downloaded from a portal). Treat as unverified until checked against the official portal.</p>
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="What we will not do" />
          <CardBody>We do not bypass CAPTCHAs, logins or anti-bot protections, and we do not assume a portal permits automated collection. Portals without a permitted access method stay disabled until one is available; you can still import lists you downloaded yourself.</CardBody>
        </Card>
        <Card>
          <CardHeader title="Records in this installation" />
          <CardBody>
            {!data ? <Skeleton className="h-20" /> : (
              <>
                <div className="flex flex-wrap gap-2">{Object.entries(data.by_origin).map(([k, v]) => <Badge key={k} tone={k === "synthetic" ? "violet" : k === "verified" ? "blue" : "amber"}>{k}: {count(v as number)}</Badge>)}</div>
                <table className="mt-3 w-full text-sm"><thead className="text-left text-xs uppercase text-muted-foreground"><tr><th className="py-1">Connector</th><th className="py-1">Last success</th><th className="py-1 text-right">Records ingested</th></tr></thead>
                  <tbody>{data.freshness.map((f: any) => <tr key={f.connector} className="border-t"><td className="py-1.5">{f.connector}</td><td className="py-1.5 num">{date(f.last_success_at, true)}</td><td className="py-1.5 text-right num">{count(f.records_total)}</td></tr>)}</tbody></table>
              </>
            )}
          </CardBody>
        </Card>
      </div>
    </div>
  );
}
