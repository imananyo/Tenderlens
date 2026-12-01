"use client";

import { Bot, Loader2, MessageSquarePlus, Send, Wrench } from "lucide-react";
import * as React from "react";
import ReactMarkdown from "react-markdown";
import Link from "next/link";

import { Button, Card, Input, cn, useToast } from "@/components/ui";
import { api, errorText } from "@/lib/api";
import { useRequireAuth } from "@/lib/auth";
import { date } from "@/lib/format";
import { useApi } from "@/lib/use-api";

const EXAMPLES = [
  "Find road construction tenders in West Bengal worth more than 50 lakh",
  "Show me tenders for solar panels closing in the next 15 days",
  "Which companies frequently win electrical works tenders?",
  "Compare the winning prices of the last 20 similar tenders for laptops",
  "How big is the market for CCTV cameras?",
  "Analyse this tender and tell me if my company qualifies",
];

type Msg = { role: string; content: string; tool_calls?: any[] };

export default function AssistantPage() {
  const user = useRequireAuth();
  const toast = useToast();
  const { data: threads, reload } = useApi<any[]>(user ? "/api/assistant/threads" : null, [user?.id]);
  const [threadId, setThreadId] = React.useState<number | null>(null);
  const [msgs, setMsgs] = React.useState<Msg[]>([]);
  const [text, setText] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const end = React.useRef<HTMLDivElement>(null);
  React.useEffect(() => { end.current?.scrollIntoView({ block: "nearest" }); }, [msgs, busy]);

  const open = async (id: number) => {
    setThreadId(id);
    try { const t = await api<any>(`/api/assistant/threads/${id}`); setMsgs(t.messages); } catch (e) { toast(errorText(e), "error"); }
  };
  const send = async (message: string) => {
    if (!message.trim() || busy) return;
    setMsgs((m) => [...m, { role: "user", content: message }]);
    setText("");
    setBusy(true);
    try {
      const r = await api<any>("/api/assistant/ask", { body: { message, thread_id: threadId } });
      setThreadId(r.thread_id);
      setMsgs((m) => [...m, { role: "assistant", content: r.answer, tool_calls: r.tool_calls }]);
      if (!threadId) reload();
    } catch (e) { toast(errorText(e), "error"); setMsgs((m) => m.slice(0, -1)); setText(message); } finally { setBusy(false); }
  };

  if (!user) return null;
  return (
    <div className="page">
      <div className="grid gap-5 lg:grid-cols-[260px_1fr]">
        <aside className="hidden lg:block">
          <Button variant="outline" className="w-full" onClick={() => { setThreadId(null); setMsgs([]); }}><MessageSquarePlus className="h-4 w-4" /> New conversation</Button>
          <div className="mt-3 space-y-0.5">
            {(threads || []).map((t) => (
              <button key={t.id} onClick={() => open(t.id)} className={cn("block w-full truncate rounded-md px-2.5 py-2 text-left text-sm hover:bg-muted", threadId === t.id && "bg-muted font-medium")}>
                {t.title}<div className="text-[11px] font-normal text-muted-foreground">{date(t.updated_at)}</div>
              </button>
            ))}
          </div>
        </aside>
        <Card className="flex h-[calc(100vh-150px)] min-h-[520px] flex-col">
          <div className="flex items-center gap-2 border-b px-4 py-3"><Bot className="h-5 w-5 text-accent" /><div><div className="font-semibold">Tender assistant</div><div className="text-xs text-muted-foreground">Answers come from database queries — every tender is linked. It never invents results.</div></div></div>
          <div className="flex-1 space-y-4 overflow-y-auto p-4">
            {!msgs.length && (
              <div className="mx-auto max-w-2xl py-6 text-center">
                <h1 className="text-xl font-semibold">What are you looking for?</h1>
                <div className="mt-4 grid gap-2 sm:grid-cols-2">{EXAMPLES.map((e) => <button key={e} onClick={() => send(e)} className="rounded-lg border bg-card p-3 text-left text-sm hover:border-accent">{e}</button>)}</div>
              </div>
            )}
            {msgs.map((m, i) => (
              <div key={i} className={cn("flex", m.role === "user" ? "justify-end" : "justify-start")}>
                <div className={cn("max-w-[88%] rounded-lg px-3.5 py-2.5 text-sm", m.role === "user" ? "bg-primary text-primary-foreground" : "border bg-card")}>
                  {m.role === "user" ? m.content : (
                    <>
                      {m.tool_calls?.map((c, j) => <div key={j} className="mb-1.5 inline-flex items-center gap-1 rounded bg-muted px-1.5 py-0.5 text-[11px] text-muted-foreground"><Wrench className="h-3 w-3" /> {c.name.replace(/_/g, " ")}</div>)}
                      <div className="prose-chat"><ReactMarkdown components={{ a: ({ href, children }) => href?.startsWith("/") ? <Link href={href}>{children}</Link> : <a href={href} target="_blank" rel="noreferrer">{children}</a> }}>{m.content}</ReactMarkdown></div>
                    </>
                  )}
                </div>
              </div>
            ))}
            {busy && <div className="flex items-center gap-2 text-sm text-muted-foreground"><Loader2 className="h-4 w-4 animate-spin" /> Querying tenders…</div>}
            <div ref={end} />
          </div>
          <form className="flex gap-2 border-t p-3" onSubmit={(e) => { e.preventDefault(); send(text); }}>
            <Input value={text} onChange={(e) => setText(e.target.value)} placeholder="Ask about tenders, buyers, competitors or prices…  Follow-ups like “only above 1 crore” keep the context." aria-label="Message" />
            <Button type="submit" disabled={busy || !text.trim()} aria-label="Send"><Send className="h-4 w-4" /></Button>
          </form>
        </Card>
      </div>
    </div>
  );
}
