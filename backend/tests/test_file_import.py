"""File import for portals that block automation: saved NIC pages, IREPS-style lists, and the imports inbox."""
from pathlib import Path

import pandas as pd

from app.ingestion.connectors.file_import import FileImportConnector
from tests.test_gepnic import PAGE1


def test_saved_nic_page_html(tmp_path: Path):
    f = tmp_path / "mahatenders_latest.html"
    f.write_text(PAGE1, encoding="utf-8")
    c = FileImportConnector(f, portal="mahatenders")
    recs = list(c.fetch())
    t = c.normalize(recs[0])
    assert t.source_tender_id == "2026_PWD_812345_1" and t.title == "Construction of CC road in Ward 12"
    assert t.state == "Maharashtra" and t.source_url == "https://mahatenders.gov.in" and t.data_origin == "unverified_import"
    assert t.organisation == "Executive Engineer Bankura" and t.reference_number == "PWD/RD/45/2026-27"


def test_ireps_style_excel(tmp_path: Path):
    f = tmp_path / "ireps.xlsx"
    pd.DataFrame([
        {"Deptt./Rly. Unit": "Northern Railway / Engineering", "Tender No.": "NR-ENG-2026-114", "Tender Title": "Supply of 52 kg rails",
         "Status": "Published", "Work Area": "Supply", "Due Date/Time": "15/12/2099 15:00", "Advertised Value": "2.5 Cr"},
    ]).to_excel(f, index=False)
    c = FileImportConnector(f, portal="ireps")
    t = c.normalize(next(iter(c.fetch())))
    assert t.source_portal == "ireps" and t.source_tender_id == "NR-ENG-2026-114" and t.title == "Supply of 52 kg rails"
    assert t.organisation == "Northern Railway / Engineering" and t.estimated_value == 2.5e7 and t.status == "active"
    assert t.closing_date.day == 15 and t.closing_date.month == 12


def test_nic_combined_title_column_in_csv(tmp_path: Path):
    f = tmp_path / "cppp.csv"
    f.write_text('S.No,e-Published Date,Bid Submission Closing Date,Tender Opening Date,Title and Ref.No./Tender ID,Organisation Chain\n'
                 '1,27-Nov-2026 06:00 PM,18-Dec-2099 03:00 PM,19-Dec-2099 03:30 PM,'
                 '"[Desilting of drains] [EE/DR/7][2026_MCD_555111_1]",Municipal Corporation||Engineering\n', encoding="utf-8")
    c = FileImportConnector(f, portal="cppp")
    t = c.normalize(next(iter(c.fetch())))
    assert t.source_tender_id == "2026_MCD_555111_1" and t.title == "Desilting of drains" and t.parent_organisation == "Municipal Corporation"


def test_imports_inbox_moves_processed_files(client):
    from app.core.config import get_settings
    from app.worker.jobs import import_inbox

    folder = get_settings().data_dir / "imports" / "ireps"
    folder.mkdir(parents=True, exist_ok=True)
    pd.DataFrame([{"Tender No.": "INBOX-1", "Tender Title": "Hiring of track machines", "Due Date/Time": "01/01/2099"}]).to_csv(folder / "list.csv", index=False)
    out = import_inbox()
    assert any(k.endswith("list.csv") and v.startswith("success") for k, v in out.items())
    assert not (folder / "list.csv").exists() and any((folder / "done").iterdir())
