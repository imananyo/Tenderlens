import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => "/", useSearchParams: () => new URLSearchParams() }));

import { BarList, Kpi } from "@/components/charts";
import { OriginBadge, StatusBadge, TenderCard } from "@/components/tender";
import type { Tender } from "@/lib/types";

const tender: Tender = {
  id: 7, public_id: "TL-26-000007", source_tender_id: "2026_PWD_1_1", title: "Construction of rural road", buyer: { id: 1, name: "Public Works Department, Odisha", slug: "pwd-odisha" },
  department: null, state: "Odisha", city: "Cuttack", country: "India", scope: "india", portal: { code: "tendersodisha", name: "Odisha e-Procurement" }, category: "Road Construction",
  procurement_type: "works", tender_type: "open", estimated_value: 24000000, estimated_value_display: "₹2.4 Cr", currency: "INR", emd: 480000,
  published_date: "2026-11-01T00:00:00", closing_date: "2099-01-01T00:00:00", status: "active", data_origin: "synthetic", source_url: "https://demo.tenderlens.invalid/x",
  funding_agency: null, sector: null, last_updated: null, l1: null,
};

describe("tender components", () => {
  it("renders a tender card with demo badge and values", () => {
    render(<TenderCard t={tender} />);
    expect(screen.getByText("Construction of rural road")).toBeInTheDocument();
    expect(screen.getByText("Demo data")).toBeInTheDocument();
    expect(screen.getByText("₹2.4 Cr")).toBeInTheDocument();
    expect(screen.getByText("EMD ₹4.8 L")).toBeInTheDocument();
    // synthetic records never show an official-source link
    expect(screen.queryByText("Source")).not.toBeInTheDocument();
  });
  it("labels statuses and origins", () => {
    render(<><StatusBadge status="under_evaluation" /><OriginBadge origin="verified" /></>);
    expect(screen.getByText("Under evaluation")).toBeInTheDocument();
    expect(screen.getByText("Verified source")).toBeInTheDocument();
  });
});

describe("charts", () => {
  it("shows an empty state for no data", () => {
    render(<BarList items={[]} />);
    expect(screen.getByText(/No data/)).toBeInTheDocument();
  });
  it("renders KPI footnotes (sample sizes)", () => {
    render(<Kpi label="Win rate" value="Not enough data" footnote="Outcome coverage 25%" />);
    expect(screen.getByText("Outcome coverage 25%")).toBeInTheDocument();
  });
});
