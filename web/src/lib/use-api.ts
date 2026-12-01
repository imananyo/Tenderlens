"use client";

import * as React from "react";

import { api, errorText } from "@/lib/api";

/** Small data hook: loading / error / data with manual reload. */
export function useApi<T>(path: string | null, deps: unknown[] = []) {
  const [data, setData] = React.useState<T | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [loading, setLoading] = React.useState<boolean>(!!path);
  const [tick, setTick] = React.useState(0);

  React.useEffect(() => {
    if (!path) { setLoading(false); return; }
    const ctrl = new AbortController();
    setLoading(true);
    setError(null);
    api<T>(path, { signal: ctrl.signal })
      .then((d) => setData(d))
      .catch((e) => { if (e?.name !== "AbortError") setError(errorText(e)); })
      .finally(() => setLoading(false));
    return () => ctrl.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, tick, ...deps]);

  return { data, error, loading, reload: () => setTick((t) => t + 1), setData };
}
