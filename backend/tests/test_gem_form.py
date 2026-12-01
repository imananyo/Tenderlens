"""GeM bid-document parser: text laid out like a real bidplus PDF (Hindi labels, control bytes, label/value lines)."""
from app.ai.extractors import PageRef, extract_risks
from app.ai.gem_form import extract_gem, is_gem_bid

P1 = ("बिड विवरण/Bid Details\nबिड /Bid End Date/Time\n12-01-2027 11:00:00\n"
      "बिड /Bid Opening\nDate/Time\n13-01-2027 11:00:00\n( )/Bid Offer\nValidity (From End Date)\n180 (Days)\n"
      "\x01 /Ministry/State Name\nMinistry Of Defence\n/Department Name\nDepartment Of Military Affairs\nOrganisation Name\nIndian Army\n"
      "% /Office Name\n***********\nContract Period\n2 Year(s) 1 Day(s)\n"
      "/Minimum Average Annual Turnover of the\nbidder (For the last 3 Financial Years\n100 Lakh (s)\n"
      "/Years of Past Experience Required\nfor same/similar service\n2 Year (s)\n"
      "8 % 5 /MSE Relaxation for Years of\nExperience and Turnover\nYes\nTotal Quantity\n12\n"
      "Item Category\nFacility Management Service- Manpower based (Version 2)\n=/Bid Number: GEM/2026/B/8119822\n")
P2 = ("G '/Document required\nfrom seller\nExperience Criteria,Bidder Turnover,Certificate (Requested in ATC)\n"
      "*In case any bidder is seeking exemption\n0% >G >/Bid to RA enabled\nNo\n5/Type of Bid\nSingle Packet Bid\n"
      "Payment Timelines\nPayments shall be made to the Seller within 30 days of issue of CRAC\n"
      "W [/Evaluation Method\nTotal value wise evaluation\n]' /Arbitration Clause\nNo\n/EMD Detail\n/EMD Amount\n200000\n"
      "/ePBG Detail\n5 (%)/ePBG Percentage(%)\n5.00\n /Duration of ePBG\nrequired (Months).\n26\n"
      "Buyer Added Bid Specific Terms and Conditions 1. Generic OPTION CLAUSE 50% : The buyer can increase or decrease the contract "
      "quantity or contract duration up to 50 percent at the time of issue of the contract.\n")


def pages():
    return [PageRef(doc="bid.pdf", doc_id=1, page=1, label="p1", text=P1), PageRef(doc="bid.pdf", doc_id=1, page=2, label="p2", text=P2)]


def test_detects_and_extracts_gem_form():
    ps = pages()
    assert is_gem_bid(ps)
    g = extract_gem(ps)
    v = {f.field: (f.value, f.page) for sec in g.values() for f in sec}
    assert v["bid_submission_end"] == ("12 Jan 2027 11:00", 1) and v["bid_opening"][0] == "13 Jan 2027 11:00"
    assert v["bid_validity"][0].startswith("180 days") and v["completion_period"][0] == "2 Year(s) 1 Day(s)"
    assert v["emd"] == ("₹200,000", 2) and v["performance_security"][0] == "5% of order value for 26 months"
    assert v["tender_id"][0] == "GEM/2026/B/8119822" and v["organisation"][0] == "Indian Army"
    assert "buyer_office" not in v  # masked office name is not reported as a value
    turnover = next(f for f in g["eligibility"] if f.field == "min_turnover")
    assert turnover.normalized == 100e5
    assert v["experience"][0].startswith("2 year") and v["mse_relaxation"][0] == "Yes"
    assert [f.value for f in g["documents"]] == ["Experience Criteria", "Bidder Turnover", "Certificate (Requested in ATC)"]
    assert v["bid_type"][0] == "Single Packet Bid" and v["evaluation_method"][0] == "Total value wise evaluation"
    assert v["arbitration"][0] == "No" and v["quantity"][0] == "12"
    assert all("\x01" not in f.quote for sec in g.values() for f in sec)


def test_option_clause_is_a_risk():
    risks = extract_risks(pages())
    oc = [r for r in risks if r.normalized == "option_clause"]
    assert oc and "50%" in oc[0].value and oc[0].severity == "high"
