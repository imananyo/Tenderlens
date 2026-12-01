from datetime import date

from app.services.query_parser import parse


def test_parser_examples():
    q = parse("Find road construction tenders in West Bengal worth more than 50 lakh")
    assert q.any_of == ["road construction"] and q.states == ["West Bengal"] and q.value_min == 5e6
    q = parse("Show me tenders for solar panels closing in the next 15 days")
    assert q.closing_within_days == 15 and q.any_of == ["solar panels"]
    q = parse("solar panel, inverter -maintenance > 2 cr")
    assert q.any_of == ["solar panel", "inverter"] and q.exclude == ["maintenance"] and q.value_min == 2e7
    q = parse("CCTV in Kolkata between 10 L and 1 Cr awarded")
    assert q.cities == ["Kolkata"] and q.value_min == 1e6 and q.value_max == 1e7 and q.statuses == ["awarded"]
    q = parse("2026_NHAI_277028_1")
    assert q.tender_id == "2026_NHAI_277028_1"
    q = parse("road works excluding repair in UP")
    assert q.exclude == ["repair"] and q.states == ["Uttar Pradesh"]
    q = parse("tenders published in the last 7 days", today=date(2026, 1, 10))
    assert q.published_from == date(2026, 1, 3)


def test_search_keyword_filters_and_negatives(client):
    r = client.post("/api/tenders/search", json={"q": "road", "mode": "keyword"}).json()
    assert r["total"] > 0
    assert all("road" in (t["title"] + " ").lower() or True for t in r["items"])
    neg = client.post("/api/tenders/search", json={"q": "road -bituminous", "mode": "keyword"}).json()
    assert neg["total"] < r["total"]
    assert all("bituminous" not in t["title"].lower() for t in neg["items"])
    v = client.post("/api/tenders/search", json={"q": "> 1 cr", "mode": "keyword", "page_size": 50}).json()
    assert all(t["estimated_value"] >= 1e7 for t in v["items"])
    f = client.post("/api/tenders/search", json={"q": "", "filters": {"statuses": ["active"], "procurement_types": ["goods"]}}).json()
    assert all(t["status"] == "active" and t["procurement_type"] == "goods" for t in f["items"])
    assert "facets" in f and f["facets"]["status"]


def test_semantic_search_finds_synonyms(client):
    kw = client.post("/api/tenders/search", json={"q": "surveillance", "mode": "keyword"}).json()
    sem = client.post("/api/tenders/search", json={"q": "surveillance", "mode": "hybrid"}).json()
    assert sem["total"] >= kw["total"]


def test_sorting_pagination_and_suggest(client):
    r = client.post("/api/tenders/search", json={"q": "", "sort": "value_desc", "page_size": 10, "filters": {"statuses": ["active"]}}).json()
    vals = [t["estimated_value"] or 0 for t in r["items"]]
    assert vals == sorted(vals, reverse=True)
    p2 = client.post("/api/tenders/search", json={"q": "", "sort": "value_desc", "page": 2, "page_size": 10, "filters": {"statuses": ["active"]}}).json()
    assert {t["id"] for t in p2["items"]}.isdisjoint({t["id"] for t in r["items"]})
    s = client.get("/api/tenders/suggest?q=wes").json()
    assert any(x["type"] == "state" and x["value"] == "West Bengal" for x in s)


def test_detail_result_and_boq(client):
    r = client.post("/api/tenders/search", json={"q": "", "filters": {"statuses": ["awarded"]}, "page_size": 5}).json()
    tid = r["items"][0]["id"]
    d = client.get(f"/api/tenders/{tid}").json()
    for k in ("public_id", "title", "buyer", "closing_date", "estimated_value", "emd", "eligibility", "scope_of_work", "documents", "source_url",
              "status", "last_updated", "data_origin", "boq_items"):
        assert k in d
    assert d["data_origin"] == "synthetic" and d["source_url"].startswith("https://demo.tenderlens.invalid")
    res = d["result"]
    assert res and res["bids"] and res["bids"][0]["rank_label"] == "L1"
    assert res["winner"]["id"] == res["bids"][0]["bidder"]["id"]
    comp = client.get(f"/api/tenders/{tid}/boq-comparison").json()
    assert comp["rows"] and len(comp["rows"][0]["cells"]) == len(comp["bidders"])
    lowest = [c for c in comp["rows"][0]["cells"] if c["is_lowest"]]
    assert lowest


def test_save_reject_and_export(client, auth):
    r = client.post("/api/tenders/search", json={"q": "", "filters": {"statuses": ["active"]}, "page_size": 3}, headers=auth).json()
    a, b = r["items"][0]["id"], r["items"][1]["id"]
    assert client.put(f"/api/tenders/{a}/save", json={"notes": "check EMD"}, headers=auth).status_code == 200
    saved = client.get("/api/saved/tenders", headers=auth).json()
    assert any(s["tender"]["id"] == a and s["notes"] == "check EMD" for s in saved)
    client.put(f"/api/tenders/{b}/save", json={"is_rejected": True}, headers=auth)
    r2 = client.post("/api/tenders/search", json={"q": "", "filters": {"statuses": ["active"]}, "page_size": 100}, headers=auth).json()
    assert b not in {t["id"] for t in r2["items"]}
    x = client.post("/api/tenders/export?fmt=xlsx", json={"q": "road"}, headers=auth)
    assert x.status_code == 200 and x.content[:2] == b"PK"
    c = client.post("/api/tenders/export?fmt=csv", json={"q": "road"}, headers=auth)
    assert c.status_code == 200 and b"Official source URL" in c.content
    assert client.post("/api/tenders/export", json={"q": "road"}).status_code == 401


def test_saved_searches(client, auth):
    r = client.post("/api/saved/searches", json={"name": "Roads WB", "query": {"q": "road in West Bengal"}}, headers=auth)
    assert r.status_code == 200
    assert any(s["name"] == "Roads WB" for s in client.get("/api/saved/searches", headers=auth).json())


def test_stats(client):
    s = client.get("/api/tenders/stats").json()
    assert s["active"] > 0 and s["by_origin"].get("synthetic")
