# Reference Analysis — tenderkart.in (public pages)

Date of inspection: 2026-11-28. Inspector: Claude Code with REA (Reasoning & Execution Agents MCP).

## 1. Method and boundaries

| Step | Tool | Result |
|---|---|---|
| Automated launch of `https://tenderkart.in/` in a REA-owned Chromium | `capture_browser_scenario` (launch mode) | **Blocked by a Cloudflare "Performing security verification" page.** Evidence `ev_a4bca8ae…`. We did **not** attempt to bypass it. |
| Normal Chrome window (isolated profile, remote debugging on loopback) opened by us like a regular visitor | Chrome + `inspect_web_page` (passive, no JS evaluation by REA) | Homepage loaded normally; accessibility tree captured (1,459 nodes). |
| Page text / link inventory of 16 public pages, visited one at a time with ~7 s spacing | read-only CDP `Runtime.evaluate` of `document.body.innerText` and `a[href]` | Text saved to a private scratch folder (not committed). |
| Pixel layout of the search page | `capture_web_screenshot` | 1553×837 desktop viewport captured. |

Rules we kept: no sign-in, no sign-up, no paid action, no CAPTCHA/anti-bot evasion, no copying of code, copy, logos or images. Everything behind "Sign in to view", "Unlock" or "Subscribe to view" is documented as **inaccessible** and re-designed from first principles.

## 2. Information architecture observed

Primary navigation: **Live Tenders · Results · Global Tenders · Competitors · Analytics · Manufacturers · Alerts · More · Pricing**, plus *Book Demo* and *Sign In*. Rotating announcement bar at the top (app download, Claude/ChatGPT integration, WhatsApp channel).

Footer tools: Latest tenders, Tender deep-dive reports, Private tenders, Publish a tender, Surety bonds, GST search, PDF utilities (edit/sign/compress/merge/extract), KML/KMZ viewer, Client API docs, MCP setup.

Public URL shapes (useful for our own routing design):

| Area | URL pattern |
|---|---|
| Search | `/tenders/filters` |
| Tender detail | `/tender/{uuid}` with in-page tabs |
| AI analysis | `/tender/{uuid}/aianalysis` |
| Company profile | `/companies/{uuid}` |
| Buyer profile | `/organisations/{slug}`, `/authority/{slug}/active` |
| Analytics | `/analytics` |
| Brand / manufacturer | `/preferred-makes` |
| Alerts | `/alerts` |
| Global | `/global-tenders`, `/global-tenders/{country}` |
| Browsing hubs | `/states`, `/portals`, `/categories`, `/authorities`, `/latest` |

## 3. Section-by-section findings

### 3.1 Homepage and search
- Hero: "AI-powered search for government tenders", one search box with a **mode switch (Tenders / Results / Competitors)**.
- Example chips show the query types it supports: keyword, organisation, state + work type, tender ID, **value expressions (`construction > 100 cr`)**.
- Feature teasers, each with a preview card: AI analysis, competitor profile, buyer profile, results (L1 + BoQ comparison), GeM, Global.
- Browse grids: 12 popular keywords with category labels, 12 states, 22 portals (GeM, CPPP eProcure, eTenders, IREPS, DEFPROC, PMGSY, CIL, NTPC, IOCL, BEL, BHEL…), 9 authorities.
- Claims we cannot verify: "180+ portals", "1 lakh+ MSMEs", "50K+ active GeM bids".

### 3.2 Live Tenders (`/tenders/filters`)
- Header with result count (1,65,197 at inspection time); search bar + green Excel export button.
- **Left filter rail**: keyword chips with *Add*, *Search in BOQ* checkbox, *Advanced Search*; date tabs **Published / Closing** with *Today, Last 7 days, Last 1 month, Pick date, All*; drill-in selectors for **Portal, State, City, Procurement type, Tender amount, Organisation, GeM filters, Category, Fee preferences, Advanced filters**; "More filters".
- Results area: *Sort (Latest)*, **List / Analytics** view toggle.
- Result card: organisation (bold), location, publish date, title (3-line clamp), chips (state, procurement type, category), value ("20 L" or "Refer Docs"), closing date, actions **Share (WhatsApp) / Reject / Save**, plus a pencil (notes).
- Pagination: Prev · 1–5 · Next with 10/20/50 per page.

### 3.3 Tender detail / results (`/tender/{id}`)
- Tabs: **Overview, AI Analysis, Bidders, Updates, Scope & Eligibility, Dates, BOQ, Documents, Preferred Makes**.
- Header: breadcrumb (Home › state), portal + stage badges (eTenders, AOC), organisation chain, location, amount, closing date, status; actions *Download, AI Analysis, View on Portal, Notes, Share, Save*; "Report wrong details".
- **Timeline**: Published → Closed → Technical evaluation → Awarded.
- **Bids table**: # · Company · Amount · Rank (L-1, L-2, L-3) · Status (Accepted-AOC, Rejected-Finance…). Amounts and contacts gated ("Sign up free to view").
- **Corrigenda**: count, latest date, before → after date diffs.
- Info blocks: tender value, EMD, closing date, inviting authority, work description, tender ID/reference (gated), tender type, product category, form of contract, period of work, source website (gated), eligibility, **documents required (grouped FEE/PREQUAL/TECHNICAL vs FINANCE with file types and "Required" flags)**, fees, pre-bid meeting, important dates, bid validity.
- **BOQ table**: Sl No, Description, Qty, Unit, Est. rate, Est. amount; grouped schedules with "… more" expansion.

### 3.4 AI Tender Analysis (`/tender/{id}/aianalysis`)
- Two modes: **Deep Analysis** and **Document Preparation** (bid file preparation); *Export analysis, Download documents, Ask AI*.
- Left index with counts: Overview, Key dates (5), Financials (5), Eligibility (4), Scope of work (4), Required documents & submission (19), **Corrigendum analysis, Contradictions, Pre-bid queries**, Risks, Contacts.
- Every finding = headline + summary + bullet details + **source chips: document file name and page numbers (p4, p10)**. Contradictions between clauses are called out explicitly. "Generated <timestamp>".
- This is the strongest pattern to emulate: **every claim cites document + page**.

### 3.5 Competitor intelligence (`/companies/{id}`)
- Company search by name **or GSTIN** (⌘K). "4,292 tenders on record"; "add another spelling" (entity resolution by users).
- Tabs: Overview, Organisations, Top competitors, Tender history, **Missed opportunities**, **Head-to-head**; time filter (All time).
- KPI tiles: total bids, awarded bids (lost / pending split), awarded value (of total bid value, conversion %), **win rate with denominator ("50.8% of 3,829 bids")**.
- Bid outcomes by count and by value: Awarded / Pending / Tech-rejected / Lost.
- Top organisations by value (share %), operating states (choropleth range + list).

### 3.6 Organisation / buyer analysis (`/organisations/{slug}`)
- Tabs: Overview, States, Top bidders, Tender feed; period filter (Last 6 months).
- Lifecycle tiles: Tenders, Active, Under evaluation, Awarded (AOC) — each with count, value and share.
- Lifecycle by count and by value; tenders by state (map + list); top bidders by value won.

### 3.7 Tender analytics (`/analytics`)
- Query by product, organisation, state or portal; default "Last 6 months".
- Report built on four questions: **01 How big is the market? (lifecycle) · 02 Who is buying? (organisations/portals/states) · 03 Who will you be up against? (top bidders by value won, won/lost/pending, win rate) · 04 What price wins? (tender feed with L1 price and L1 bidder)**, with an Excel export.
- Each section ends with a one-line plain-language insight ("One buyer holds 31% of the open value").

### 3.8 Manufacturers (`/preferred-makes`)
- Brand search across "approved makes" lists extracted from tender annexures; counts of tenders, authorities, and "rival-only" tenders (where a competitor brand is named and yours isn't).
- Funnel: tender published → qualified bidders → contract awarded → contractor contacted (lead workflow).

### 3.9 Alerts (`/alerts`)
- Free daily email at 09:00 with **one Excel sheet** of new matching tenders.
- Builder sections: keywords (paste list), predefined topic filters, states, cities, procurement type, organisations, min/max value.

### 3.10 Global tenders (`/global-tenders`)
- "2,362 open right now · 11 procurement sources · 233 countries"; country selector; popular countries for Indian bidders.

### 3.11 Pricing (`/pricing`)
- Annual plans in INR + 18% GST: **Pro**, **Enterprise** (most popular), **Enterprise Plus** (4× limits), **Custom**. 1-year / 2-year toggle (save 20%). Add-on: MCP access.
- Metered features per month: tender downloads, AI-assisted filing, competitor intelligence lookups, company contacts. Search and alerts unlimited.

### 3.12 Other
- Public API docs and an MCP server (use inside Claude/ChatGPT).
- SEO hubs (states/portals/categories/authorities) and thousands of free "deep dive" reports.

## 4. Inaccessible functionality (requires login or payment)

Bid amounts, bidder contact details, tender IDs/source URLs on some records, full BoQ comparison, alert creation, saved tenders, notes, document downloads, AI "Ask" follow-ups, document preparation, head-to-head, missed opportunities. **We designed original equivalents** (see FEATURE_SPECIFICATION.md) without observing their internals.

## 5. UX observations worth adopting (as patterns, not copies)

1. One search box with a mode switch and natural value expressions (`> 100 cr`).
2. Filter rail with summarised current value ("State · All · Select ›").
3. Indian number formatting (lakh/crore, `1,65,197`).
4. Lifecycle language: Active → Under evaluation → AOC.
5. Win rate always shown with its denominator.
6. AI findings always cite file + page; explicit contradiction and risk sections.
7. Insight sentence under every chart.
8. Empty values shown as "Refer docs", not zero.

## 6. Things we will do differently

- Synthetic records are visibly badged; "coverage" is computed from data actually ingested, never marketing numbers.
- Win rate hidden when sample size or outcome completeness is too low.
- Every tender shows its source portal, source URL and last-ingested timestamp.
- Original visual identity: "Tenderlens" brand, navy/indigo palette, our own icons (lucide), our own copy.
