"""Generates realistic tender documents with known facts on known pages."""
from __future__ import annotations

import io

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas


def _page(c, lines):
    y = 800
    for ln in lines:
        c.drawString(50, y, ln)
        y -= 16
    c.showPage()


def tender_pdf(closing: str = "15/12/2031", scanned_last_page: bool = False) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    _page(c, [
        "OFFICE OF THE EXECUTIVE ENGINEER",
        "Public Works Department, Highway Division Kolkata",
        "NOTICE INVITING TENDER",
        "Tender ID: 2031_PWD_778899_1",
        "Name of Work: Construction of 4.5 km bituminous road from Barasat to Madhyamgram",
        "Estimated cost put to tender: Rs. 2,40,00,000/-",
        f"Last date and time for bid submission: {closing} 15:00 hrs",
        "Date of opening of technical bids: 16/12/2031 at 11:00 hrs",
        "Pre-bid meeting: 05/12/2031 at 11:30 hrs in the office of the Executive Engineer.",
    ])
    _page(c, [
        "2. EARNEST MONEY AND FEES",
        "Earnest Money Deposit (EMD) of Rs. 4,80,000/- shall be paid online.",
        "Tender document fee of Rs. 5,000/- (non-refundable).",
        "Performance security of 10% of the contract value shall be furnished within 15 days.",
        "Period of completion: 12 (twelve) months from the date of issue of work order.",
        "Bid validity: 120 days from the date of opening.",
    ])
    _page(c, [
        "3. ELIGIBILITY CRITERIA",
        "The bidder must have an average annual turnover of not less than 30% of the estimated cost",
        "during the last 3 financial years.",
        "The bidder should have completed at least one similar work of value not less than 40% of the",
        "estimated cost in the last 5 years.",
        "The bidder must hold a valid ISO 9001 certificate and a valid electrical contractor licence.",
        "Bids without EMD shall be summarily rejected.",
    ])
    _page(c, [
        "4. DOCUMENTS TO BE SUBMITTED",
        "The bidder shall upload scanned copies of the following documents:",
        "a) Certificate of incorporation / registration certificate",
        "b) Copy of GST registration certificate",
        "c) Copy of PAN card",
        "d) Audited balance sheets for the last 3 years",
        "e) Experience certificates of similar works",
        "Payment: 90% payment shall be released within 30 days of submission of RA bill.",
        "Liquidated damages at 0.5% per week subject to maximum 10% of contract value.",
        "Contact: ee.highway@example.gov.in, Phone: 033-22334455",
    ])
    if scanned_last_page:
        c.drawImage  # an image-only page has no text layer
        c.rect(50, 400, 400, 300, fill=1)
        c.showPage()
    c.save()
    return buf.getvalue()


def boq_xlsx() -> bytes:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "BOQ"
    ws.append(["Sl No", "Description of item", "Quantity", "Unit", "Rate", "Amount"])
    ws.append([1, "Earthwork in excavation", 12000, "cum", 250, 3000000])
    ws.append([2, "Granular sub-base", 5000, "cum", 1800, 9000000])
    ws.append([3, "Bituminous concrete 30 mm", 1200, "cum", 9500, 11400000])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def corrigendum_docx() -> bytes:
    import docx

    d = docx.Document()
    d.add_heading("Corrigendum No. 1", level=1)
    d.add_paragraph("The last date for bid submission is extended to 22/12/2031 15:00 hrs.")
    d.add_paragraph("All other terms and conditions remain unchanged.")
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()
