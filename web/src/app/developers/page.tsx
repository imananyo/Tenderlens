import Link from "next/link";

export const metadata = { title: "API" };

const CODE = `curl -H "X-API-Key: tl_your_key" \\
  "http://localhost:3410/api/v1/tenders?q=road%20in%20West%20Bengal%20%3E%2050%20lakh&page_size=20"

curl -H "X-API-Key: tl_your_key" "http://localhost:3410/api/v1/tenders/TL-26-000123"`;

export default function Developers() {
  return (
    <div className="page max-w-4xl">
      <h1 className="h1">API access</h1>
      <p className="mt-2 text-sm text-muted-foreground">Read-only REST endpoints for integrating tender data into your ERP, CRM or BI tools. Create keys under <Link className="link" href="/settings?tab=api">Settings → API keys</Link> (Enterprise plans).</p>
      <div className="mt-5 space-y-4 text-sm">
        <div className="rounded-lg border bg-card p-4">
          <h2 className="font-semibold">Endpoints</h2>
          <ul className="mt-2 list-disc space-y-1 pl-5">
            <li><code>GET /api/v1/tenders</code> — search. Params: <code>q</code> (same syntax as the search box), <code>state</code>, <code>status</code>, <code>page</code>, <code>page_size</code> (≤100), <code>include_demo</code>.</li>
            <li><code>GET /api/v1/tenders/{"{public_id}"}</code> — full record incl. BOQ, documents, corrigenda and L1.</li>
          </ul>
          <p className="mt-2 text-muted-foreground">Every record carries <code>data_origin</code>, <code>source_url</code> and <code>last_updated</code>.</p>
        </div>
        <pre className="overflow-x-auto rounded-lg bg-navy-900 p-4 text-[12.5px] text-blue-50">{CODE}</pre>
        <p className="text-muted-foreground">Interactive OpenAPI docs for the whole backend are served at <code>/docs</code> on the API server (port 8410).</p>
      </div>
    </div>
  );
}
