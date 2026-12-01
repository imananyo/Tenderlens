"use client";

import { Suspense } from "react";

import { TenderSearch } from "@/components/tender-search";

const PRESET = { title: "Live tenders", subtitle: "Indian government tenders across central, state and PSU sources.", defaultStatuses: ["active"], scope: "india" as const };

export default function TendersPage() {
  return <Suspense><TenderSearch preset={PRESET} /></Suspense>;
}
