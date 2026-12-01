from app.services.analytics import win_rate


def test_win_rate_requires_coverage():
    assert win_rate(3, 1, 4)["value"] is None  # only 4 decided
    r = win_rate(6, 4, 12)
    assert r["value"] == 60.0 and r["reliable"]
    assert win_rate(6, 4, 40)["value"] is None  # 25% coverage


def test_analytics_sections(client, auth):
    r = client.post("/api/analytics", json={"q": "road", "window": "all"}, headers=auth)
    assert r.status_code == 200
    d = r.json()
    m = d["market"]
    assert m["tenders"] > 0 and m["tenders"] == sum(m[k]["count"] for k in ("active", "under_evaluation", "awarded", "closed", "cancelled"))
    assert d["buyers"]["organisations"] and d["buyers"]["states"] and d["buyers"]["monthly"]
    assert d["bidders"]["top_winners"]
    assert d["feed"] and "l1" in d["feed"][0]
    assert d["insights"]["market"]
    b = d["buyers"]
    assert sum(x["count"] for x in b["closing"]["buckets"]) + b["closing"]["no_date"] == m["active"]["count"]
    assert len(b["daily"]) >= 1 and {"day", "label", "count"} <= set(b["daily"][0])
    assert b["procurement_types"] and b["tender_types"] and "state_coverage" in b
    assert m["has_values"] in (True, False) and "closing_soon" in m
    counts = [o["count"] for o in b["organisations"]]
    assert counts == sorted(counts, reverse=True)  # ranked by tender count, not by (often missing) value
    x = client.post("/api/analytics/export", json={"q": "road", "window": "12m"}, headers=auth)
    assert x.status_code == 200 and x.content[:2] == b"PK"


def test_company_profile_and_h2h(client, auth):
    cs = client.get("/api/companies?q=").json()
    assert cs and cs[0]["bids"] > 0
    p = client.get(f"/api/companies/{cs[0]['id']}", headers=auth).json()
    k = p["kpis"]
    assert k["participated"] == cs[0]["bids"]
    assert k["participated"] == k["won"] + k["lost"] + k["pending"] + k["tech_rejected"]
    assert "coverage" in k["win_rate"] and "decided" in k["win_rate"]
    assert p["yearly"] and p["value_distribution"]
    if p["competitors"]:
        other = p["competitors"][0]["bidder"]["id"]
        h = client.get(f"/api/companies/{cs[0]['id']}/vs/{other}", headers=auth).json()
        assert h["encounters"] == p["competitors"][0]["encounters"]
    assert client.get(f"/api/companies/{cs[0]['id']}").status_code == 401


def test_buyer_profile(client):
    bs = client.get("/api/buyers?q=public works").json()
    assert bs
    p = client.get(f"/api/buyers/{bs[0]['slug']}?window=all").json()
    assert p["market"]["tenders"] > 0 and "major_suppliers" in p and "monthly" in p


def test_product_and_brand(client):
    p = client.get("/api/products?q=laptop&window=all").json()
    assert p["tender_count"] > 0 and p["price_table"]
    assert p["opportunity"]["score"] is not None
    b = client.get("/api/brands?q=Compunova").json()
    assert b["tenders"] > 0 and b["top_authorities"]


def test_global_options(client):
    g = client.get("/api/global/options").json()
    assert any(s["key"] == "worldbank" and s["enabled"] for s in g["sources"])
    assert any(s["key"] == "ungm" and not s["enabled"] for s in g["sources"])
    r = client.post("/api/tenders/search", json={"q": "", "filters": {"scope": "global"}}).json()
    assert r["total"] > 0 and all(t["scope"] == "global" for t in r["items"])
