# Tenderlens — UI/UX Specification

## Brand
- Name: **Tenderlens** — "see every tender clearly". Logo: a lens/magnifier ring around a document fold (inline SVG, original).
- Voice: plain, factual, numbers-first. Never hype coverage we don't have.

## Design tokens (Tailwind theme, CSS variables)
| Token | Light | Dark |
|---|---|---|
| `--background` | #F7F9FC | #0B1220 |
| `--card` | #FFFFFF | #111A2E |
| `--border` | #E3E8F0 | #22304A |
| `--primary` (navy) | #12305C | #8DB4FF |
| `--accent` (blue) | #2563EB | #3B82F6 |
| `--muted-fg` | #5B6B82 | #93A3BC |
| status active | emerald-600 | emerald-400 |
| status evaluation | amber-600 | amber-400 |
| status awarded | indigo-600 | indigo-400 |
| status closed/cancelled | slate-500 | slate-400 |
| demo data badge | violet-100 / violet-700 | |

Typography: Inter (via `next/font`), 14px base for data views, tabular numerals for money columns. Radius 8px cards, 6px controls. Shadow: `0 1px 2px rgb(16 24 40 / .05)`.

## Layout
- **Top bar** (64px): logo · global search (⌘K) · primary nav (Tenders, Results, Analytics, Competitors, Buyers, Products, Global, AI Analysis, Assistant) · alerts bell · user menu.
- **App pages**: max-width 1400px, 24px gutters; on < 768px nav collapses to a sheet, filter rail becomes a bottom drawer, tables become stacked cards.
- **Search page**: 300px filter rail (collapsible sections, each showing current value) + results column (toolbar: count · sort · view toggle list/table/analytics · export).
- **Detail pages**: header block (breadcrumb, badges, title, key facts strip, actions) + sticky tab bar + two-column body (main 2/3, facts sidebar 1/3).

## Components (shadcn/ui-style, in `web/src/components/ui`)
Button, Input, Badge, Card, Tabs, Table, Select, Dialog/Sheet, Tooltip, Skeleton, Toast, Progress, Checkbox, Textarea, DropdownMenu.
Domain components: `TenderCard`, `TenderTable`, `StatusBadge`, `OriginBadge`, `Money`, `FilterRail`, `KpiTile` (value, label, n/coverage footnote), `ChartCard` (title, insight sentence, chart, empty state), `BidsTable`, `BoqMatrix`, `CitationChip` (file · p.N, opens viewer), `ReadinessGauge`, `ChecklistItem`, `ChatPanel`.

## Charts (Recharts)
Bar (top buyers/bidders), line/area (monthly trend), pie/donut (lifecycle, portals; max 6 slices + "Other"), **India state tile map** (original hex-tile grid, coloured by value — no third-party map assets), stacked bar (won/lost/pending), scatter (bid price vs estimate). Every chart: title, one-sentence insight, accessible table toggle, empty state.

## States
- Loading: skeleton rows/cards matching final layout.
- Empty: icon + one sentence + one action ("Clear filters", "Create alert from this search").
- Error: inline banner with retry; never a blank page.
- Low data: KPI shows "—" with "insufficient data (n=3)".
- AI running: stepper of pipeline stages with live status.

## Key flows
1. Search → result card → detail (tabs) → save / create alert / analyse documents.
2. Upload documents → pipeline progress → report with citation chips → ask follow-up → export.
3. Analytics query → four sections → click bidder → competitor profile → click tender.
4. Assistant question → tool calls shown as "Searched 1,240 tenders with filters…" → results with links.

## Accessibility
WCAG AA contrast, focus rings, all icons labelled, tables with headers, charts with table alternative, keyboard ⌘K search.
