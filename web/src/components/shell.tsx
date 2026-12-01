"use client";

import * as Dropdown from "@radix-ui/react-dropdown-menu";
import { Bell, ChevronDown, LogOut, Menu, Moon, Sun, X } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import * as React from "react";

import { Button, cn } from "@/components/ui";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";

export function Logo({ className }: { className?: string }) {
  return (
    <Link href="/" className={cn("flex items-center gap-2 font-semibold text-primary", className)} aria-label="Tenderlens home">
      <svg width="28" height="28" viewBox="0 0 32 32" aria-hidden>
        <rect x="6" y="4" width="15" height="20" rx="2.5" fill="currentColor" opacity="0.14" />
        <path d="M9 9h9M9 13h7M9 17h5" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
        <circle cx="20" cy="19" r="6.2" fill="none" stroke="hsl(var(--accent))" strokeWidth="2.4" />
        <path d="M24.5 23.5 28 27" stroke="hsl(var(--accent))" strokeWidth="2.6" strokeLinecap="round" />
      </svg>
      <span className="text-[17px] tracking-tight">Tender<span className="text-accent">lens</span></span>
    </Link>
  );
}

const NAV = [
  { href: "/tenders", label: "Tenders" },
  { href: "/results", label: "Results" },
  { href: "/analytics", label: "Analytics" },
  { href: "/companies", label: "Competitors" },
  { href: "/buyers", label: "Buyers" },
  { href: "/products", label: "Products" },
  { href: "/global", label: "Global" },
  { href: "/analysis", label: "AI Analysis" },
  { href: "/assistant", label: "Assistant" },
];

function useTheme() {
  const [dark, setDark] = React.useState(false);
  React.useEffect(() => {
    let saved: string | null = null;
    try { saved = localStorage.getItem("tl_theme"); } catch { /* ignore */ }
    const d = saved ? saved === "dark" : window.matchMedia?.("(prefers-color-scheme: dark)").matches;
    setDark(!!d);
    document.documentElement.classList.toggle("dark", !!d);
  }, []);
  const toggle = () => {
    const d = !dark;
    setDark(d);
    document.documentElement.classList.toggle("dark", d);
    try { localStorage.setItem("tl_theme", d ? "dark" : "light"); } catch { /* ignore */ }
  };
  return { dark, toggle };
}

function NotificationsBell() {
  const [n, setN] = React.useState<{ unread: number; items: any[] } | null>(null);
  const load = React.useCallback(() => { api("/api/notifications").then(setN).catch(() => {}); }, []);
  React.useEffect(() => { load(); const t = setInterval(load, 60000); return () => clearInterval(t); }, [load]);
  return (
    <Dropdown.Root onOpenChange={(o) => o && load()}>
      <Dropdown.Trigger asChild>
        <button className="relative rounded-md p-2 text-muted-foreground hover:bg-muted hover:text-foreground" aria-label={`Notifications${n?.unread ? `, ${n.unread} unread` : ""}`}>
          <Bell className="h-[18px] w-[18px]" />
          {!!n?.unread && <span className="absolute right-1 top-1 min-w-[16px] rounded-full bg-accent px-1 text-center text-[10px] font-semibold leading-4 text-white">{n.unread > 9 ? "9+" : n.unread}</span>}
        </button>
      </Dropdown.Trigger>
      <Dropdown.Portal>
        <Dropdown.Content align="end" sideOffset={6} className="z-50 w-[340px] rounded-lg border bg-card p-1 shadow-xl">
          <div className="flex items-center justify-between px-3 py-2">
            <span className="text-sm font-semibold">Notifications</span>
            {!!n?.unread && <button className="text-xs text-accent" onClick={() => api("/api/notifications/read", { method: "POST" }).then(load)}>Mark all read</button>}
          </div>
          <div className="max-h-[360px] overflow-y-auto">
            {!n?.items?.length && <p className="px-3 py-6 text-center text-sm text-muted-foreground">You're all caught up.</p>}
            {n?.items?.slice(0, 12).map((x) => (
              <Dropdown.Item key={x.id} asChild>
                <Link href={x.link || "/dashboard"} className={cn("block rounded-md px-3 py-2 text-sm outline-none hover:bg-muted focus:bg-muted", !x.is_read && "bg-blue-50/60 dark:bg-blue-950/40")}>
                  <div className="line-clamp-2 font-medium">{x.title}</div>
                  {x.body && <div className="mt-0.5 line-clamp-2 text-xs text-muted-foreground">{x.body}</div>}
                </Link>
              </Dropdown.Item>
            ))}
          </div>
          <Link href="/alerts" className="block border-t px-3 py-2 text-center text-xs text-accent">Manage alerts</Link>
        </Dropdown.Content>
      </Dropdown.Portal>
    </Dropdown.Root>
  );
}

export function Shell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const router = useRouter();
  const { user, logout } = useAuth();
  const { dark, toggle } = useTheme();
  const [open, setOpen] = React.useState(false);
  React.useEffect(() => { setOpen(false); }, [path]);
  React.useEffect(() => {
    // After a new build, a tab opened before it asks for page files that no longer exist ("ChunkLoadError").
    // Reload once to pick up the new build instead of showing a broken page.
    const stale = (msg: string) => /ChunkLoadError|Loading chunk [\w-]+ failed|Failed to fetch dynamically imported module/i.test(msg);
    const reloadOnce = () => {
      try {
        if (sessionStorage.getItem("tl-reloaded-for-build")) return;
        sessionStorage.setItem("tl-reloaded-for-build", "1");
      } catch { /* storage blocked: still reload once */ }
      window.location.reload();
    };
    const onError = (e: ErrorEvent) => { if (stale(String(e.message || e.error))) reloadOnce(); };
    const onRejection = (e: PromiseRejectionEvent) => { if (stale(String(e.reason?.name || "") + " " + String(e.reason?.message || e.reason))) reloadOnce(); };
    window.addEventListener("error", onError);
    window.addEventListener("unhandledrejection", onRejection);
    const t = setTimeout(() => { try { sessionStorage.removeItem("tl-reloaded-for-build"); } catch { /* ignore */ } }, 15000);
    return () => { window.removeEventListener("error", onError); window.removeEventListener("unhandledrejection", onRejection); clearTimeout(t); };
  }, []);
  const active = (href: string) => path === href || path.startsWith(href + "/");

  return (
    <div className="flex min-h-screen flex-col">
      <header className="sticky top-0 z-40 border-b bg-card/95 backdrop-blur supports-[backdrop-filter]:bg-card/80">
        <div className="mx-auto flex h-14 max-w-[1400px] items-center gap-3 px-4 md:px-6">
          <button className="rounded-md p-2 hover:bg-muted xl:hidden" onClick={() => setOpen((o) => !o)} aria-label="Open menu">
            {open ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
          </button>
          <Logo />
          <nav className="ml-4 hidden items-center gap-0.5 xl:flex" aria-label="Primary">
            {NAV.map((n) => (
              <Link key={n.href} href={n.href} className={cn("rounded-md px-2.5 py-1.5 text-[13.5px] font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-foreground", active(n.href) && "bg-navy-50 text-primary dark:bg-muted")}>
                {n.label}
              </Link>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-1">
            <button onClick={toggle} className="rounded-md p-2 text-muted-foreground hover:bg-muted" aria-label={dark ? "Switch to light theme" : "Switch to dark theme"}>
              {dark ? <Sun className="h-[18px] w-[18px]" /> : <Moon className="h-[18px] w-[18px]" />}
            </button>
            {user ? (
              <>
                <NotificationsBell />
                <Dropdown.Root>
                  <Dropdown.Trigger asChild>
                    <button className="flex items-center gap-1.5 rounded-md py-1 pl-1 pr-2 hover:bg-muted" aria-label="Account menu">
                      <span className="flex h-7 w-7 items-center justify-center rounded-full bg-primary text-xs font-semibold text-primary-foreground">{(user.full_name || user.email)[0]?.toUpperCase()}</span>
                      <ChevronDown className="h-3.5 w-3.5 text-muted-foreground" />
                    </button>
                  </Dropdown.Trigger>
                  <Dropdown.Portal>
                    <Dropdown.Content align="end" sideOffset={6} className="z-50 min-w-[220px] rounded-lg border bg-card p-1 text-sm shadow-xl">
                      <div className="px-3 py-2">
                        <div className="font-medium">{user.full_name || user.email}</div>
                        <div className="text-xs text-muted-foreground">{user.current_workspace?.name} · {user.workspaces?.[0]?.plan?.replace("_", " ")}</div>
                      </div>
                      <Dropdown.Separator className="my-1 h-px bg-border" />
                      {[["/dashboard", "Dashboard"], ["/saved", "Saved tenders"], ["/alerts", "Alerts"], ["/settings", "Settings & team"], ["/pricing", "Plans & billing"], ...(user.is_platform_admin ? [["/admin", "Admin console"]] : [])].map(([href, label]) => (
                        <Dropdown.Item key={href} asChild>
                          <Link href={href} className="block rounded-md px-3 py-1.5 outline-none hover:bg-muted focus:bg-muted">{label}</Link>
                        </Dropdown.Item>
                      ))}
                      <Dropdown.Separator className="my-1 h-px bg-border" />
                      <Dropdown.Item onSelect={() => { logout(); router.push("/"); }} className="flex cursor-pointer items-center gap-2 rounded-md px-3 py-1.5 text-red-600 outline-none hover:bg-muted focus:bg-muted">
                        <LogOut className="h-4 w-4" /> Sign out
                      </Dropdown.Item>
                    </Dropdown.Content>
                  </Dropdown.Portal>
                </Dropdown.Root>
              </>
            ) : (
              <>
                <Button asChild variant="ghost" size="sm"><Link href="/login">Sign in</Link></Button>
                <Button asChild size="sm" className="hidden sm:inline-flex"><Link href="/signup">Create free account</Link></Button>
              </>
            )}
          </div>
        </div>
        {open && (
          <nav className="border-t bg-card px-4 py-2 xl:hidden" aria-label="Mobile">
            <div className="grid grid-cols-2 gap-1 sm:grid-cols-3">
              {NAV.concat(user ? [{ href: "/dashboard", label: "Dashboard" }, { href: "/alerts", label: "Alerts" }, { href: "/saved", label: "Saved" }] : []).map((n) => (
                <Link key={n.href} href={n.href} className={cn("rounded-md px-3 py-2 text-sm font-medium hover:bg-muted", active(n.href) && "bg-muted text-primary")}>{n.label}</Link>
              ))}
            </div>
          </nav>
        )}
      </header>
      <main className="flex-1">{children}</main>
      <footer className="border-t bg-card">
        <div className="mx-auto flex max-w-[1400px] flex-col gap-2 px-4 py-6 text-xs text-muted-foreground md:flex-row md:items-center md:justify-between md:px-6">
          <span>Tenderlens — tender intelligence for Indian businesses. Every tender links to its official source.</span>
          <span className="flex gap-4">
            <Link href="/pricing" className="hover:text-foreground">Pricing</Link>
            <Link href="/sources" className="hover:text-foreground">Data sources</Link>
            <Link href="/developers" className="hover:text-foreground">API</Link>
          </span>
        </div>
      </footer>
    </div>
  );
}
