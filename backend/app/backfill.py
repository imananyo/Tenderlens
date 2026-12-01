"""On-demand GeM jobs (same code and locks the scheduler uses):

  python -m app.backfill                      full re-read of ongoing bids + cancelled list (daily 01:30 IST job)
  python -m app.backfill gem [max_pages]      same as above
  python -m app.backfill results [max] [days] GeM bid results: sellers, offered prices, L1, awards
  python -m app.backfill emd [max_bids]       read EMD from open GeM bid PDFs not checked yet (hourly job)
"""
from __future__ import annotations

import sys

from app.core.logging import setup_logging
from app.worker.jobs import gem_emd, gem_reconcile, gem_results

if __name__ == "__main__":
    setup_logging()
    mode = sys.argv[1] if len(sys.argv) > 1 else "gem"
    if mode == "results":
        n = int(sys.argv[2]) if len(sys.argv) > 2 else 3000
        days = int(sys.argv[3]) if len(sys.argv) > 3 else 60
        print(gem_results(max_results=n, days_back=days), flush=True)
    elif mode == "emd":
        print(gem_emd(max_bids=int(sys.argv[2]) if len(sys.argv) > 2 else 50000), flush=True)
    else:
        print(gem_reconcile(max_pages=int(sys.argv[2]) if len(sys.argv) > 2 else 6000), flush=True)
