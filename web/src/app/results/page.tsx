"use client";

import { Suspense } from "react";

import { TenderSearch } from "@/components/tender-search";

const PRESET = {
  title: "Tender results",
  subtitle: "Awarded and under-evaluation tenders with bidders, L1 prices and award details. Open a tender for the full bid table and BOQ comparison.",
  defaultStatuses: ["awarded", "under_evaluation"],
  defaultView: "table" as const,
  scope: "india" as const,
};

export default function ResultsPage() {
  return <Suspense><TenderSearch preset={PRESET} /></Suspense>;
}
