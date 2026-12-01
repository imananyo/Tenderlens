export type Tender = {
  id: number;
  public_id: string;
  source_tender_id: string;
  title: string;
  buyer: { id: number; name: string; slug: string } | null;
  department: string | null;
  state: string | null;
  city: string | null;
  country: string;
  scope: string;
  portal: { code: string; name: string } | null;
  category: string | null;
  procurement_type: string;
  tender_type: string;
  estimated_value: number | null;
  estimated_value_display: string;
  currency: string;
  emd: number | null;
  published_date: string | null;
  closing_date: string | null;
  status: string;
  data_origin: "verified" | "synthetic" | "unverified_import";
  source_url: string;
  funding_agency: string | null;
  sector: string | null;
  last_updated: string | null;
  l1?: { price: number | null; bidder: { id: number; name: string; slug: string }; won: boolean } | null;
  saved?: boolean;
};

export type Finding = {
  field: string;
  label: string;
  value: string;
  quote: string;
  doc: string;
  doc_id: number;
  page: number;
  page_label: string;
  normalized?: number | string | null;
  severity?: string | null;
  method?: string;
  extra?: Record<string, unknown>;
};

export type User = {
  id: number;
  email: string;
  full_name: string;
  is_platform_admin: boolean;
  workspaces: { id: number; name: string; role: string; plan: string }[];
  current_workspace?: { id: number; name: string; role: string };
};

export type WinRate = { value: number | null; decided: number; participated: number; coverage: number; reliable: boolean; note: string | null };
