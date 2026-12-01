"use client";

import { Search } from "lucide-react";
import { useRouter } from "next/navigation";
import * as React from "react";

import { Button, cn } from "@/components/ui";
import { api } from "@/lib/api";

type Suggestion = { type: string; label: string; value: string; slug?: string };

export function SearchBox({ initial = "", onSearch, size = "default", placeholder, target = "/tenders" }: {
  initial?: string; onSearch?: (q: string) => void; size?: "default" | "lg"; placeholder?: string; target?: string;
}) {
  const router = useRouter();
  const [q, setQ] = React.useState(initial);
  const [sugs, setSugs] = React.useState<Suggestion[]>([]);
  const [open, setOpen] = React.useState(false);
  const [idx, setIdx] = React.useState(-1);
  React.useEffect(() => { setQ(initial); }, [initial]);

  React.useEffect(() => {
    const last = q.split(",").pop()?.trim() || "";
    if (last.length < 2) { setSugs([]); return; }
    const t = setTimeout(() => api<Suggestion[]>(`/api/tenders/suggest?q=${encodeURIComponent(last)}`).then(setSugs).catch(() => setSugs([])), 180);
    return () => clearTimeout(t);
  }, [q]);

  const submit = (value = q) => {
    setOpen(false);
    if (onSearch) onSearch(value);
    else router.push(`${target}?q=${encodeURIComponent(value)}`);
  };
  const pick = (s: Suggestion) => {
    if (s.type === "organisation" && s.slug && !onSearch) { router.push(`/buyers/${s.slug}`); return; }
    const parts = q.split(",");
    parts[parts.length - 1] = (parts.length > 1 ? " " : "") + (s.type === "state" || s.type === "city" ? `in ${s.value}` : s.value);
    const nq = parts.join(",");
    setQ(nq);
    submit(nq);
  };

  return (
    <form className="relative flex w-full gap-2" role="search" onSubmit={(e) => { e.preventDefault(); submit(); }}>
      <div className="relative flex-1">
        <Search className={cn("pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground", size === "lg" ? "h-5 w-5" : "h-4 w-4")} />
        <input
          value={q}
          onChange={(e) => { setQ(e.target.value); setOpen(true); setIdx(-1); }}
          onFocus={() => setOpen(true)}
          onBlur={() => setTimeout(() => setOpen(false), 150)}
          onKeyDown={(e) => {
            if (!open || !sugs.length) return;
            if (e.key === "ArrowDown") { e.preventDefault(); setIdx((i) => Math.min(i + 1, sugs.length - 1)); }
            if (e.key === "ArrowUp") { e.preventDefault(); setIdx((i) => Math.max(i - 1, -1)); }
            if (e.key === "Enter" && idx >= 0) { e.preventDefault(); pick(sugs[idx]); }
          }}
          placeholder={placeholder || "Search by keyword, organisation, state, tender ID… e.g. road in West Bengal > 50 lakh"}
          aria-label="Search tenders"
          aria-autocomplete="list"
          className={cn("w-full rounded-md border border-input bg-card pl-10 pr-3 shadow-sm placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
            size === "lg" ? "h-12 text-[15px]" : "h-10 text-sm")}
        />
        {open && sugs.length > 0 && (
          <ul className="absolute left-0 right-0 top-full z-30 mt-1 overflow-hidden rounded-md border bg-card py-1 text-sm shadow-xl" role="listbox">
            {sugs.map((s, i) => (
              <li key={`${s.type}-${s.label}-${i}`} role="option" aria-selected={i === idx}>
                <button type="button" onMouseDown={(e) => e.preventDefault()} onClick={() => pick(s)} className={cn("flex w-full items-center gap-2 px-3 py-1.5 text-left hover:bg-muted", i === idx && "bg-muted")}>
                  <span className="w-20 shrink-0 text-[11px] uppercase tracking-wide text-muted-foreground">{s.type}</span>
                  <span className="truncate">{s.label}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
      <Button type="submit" variant="accent" size={size === "lg" ? "lg" : "default"} className={size === "lg" ? "px-6" : ""}>Search</Button>
    </form>
  );
}
