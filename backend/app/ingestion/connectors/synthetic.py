"""Synthetic demonstration data.

Every record is labelled data_origin="synthetic", carries a `demo.tenderlens.invalid` source URL, and uses
fictional bidder companies and fictional product brands. Buyer names are generic department types so the
analytics look realistic, but the tenders themselves are invented and must never be presented as live.
"""
from __future__ import annotations

import math
import random
from collections.abc import Iterator
from datetime import datetime, timedelta

from app.core.utils import normalize_company
from app.ingestion.base import BaseConnector, BidIn, BoqIn, ConnectorInfo, CorrigendumIn, DocumentIn, RawRecord, ResultIn, TenderIn
from app.services.geo import CITIES

DEMO_HOST = "https://demo.tenderlens.invalid"

# (name, industry, procurement_type, value range INR, title templates, boq templates)
# boq template: (description, unit, rate_lo, rate_hi, qty_lo, qty_hi, product_key, makes)
CATEGORIES = [
    ("Road Construction", "Infrastructure", "works", (2e6, 8e8),
     ["Construction of {km} km bituminous road from {a} to {b}", "Strengthening and widening of {a}-{b} road ({km} km)",
      "Improvement of rural road under PMGSY package {pkg}", "Periodic maintenance of {a} - {b} highway stretch"],
     [("Earthwork in excavation for roadway", "cum", 180, 320, 2000, 60000, "earthwork", []),
      ("Granular sub-base (GSB) grading II", "cum", 1400, 2100, 500, 20000, "gsb", []),
      ("Wet mix macadam (WMM)", "cum", 1900, 2600, 400, 15000, "wmm", []),
      ("Dense bituminous macadam 50 mm", "cum", 7800, 9800, 100, 6000, "bitumen dbm", ["Petrova", "Bitucore"]),
      ("Bituminous concrete 30 mm", "cum", 8500, 11000, 80, 4000, "bituminous concrete", ["Petrova", "Bitucore"]),
      ("Road signage and thermoplastic marking", "sqm", 600, 950, 200, 5000, "road marking", ["Signova"])]),
    ("Bridge and Culvert Works", "Infrastructure", "works", (5e6, 6e8),
     ["Construction of minor bridge over {river} at {a}", "Construction of box culverts on {a}-{b} road", "Rehabilitation of RCC bridge at {a}"],
     [("RCC M30 for substructure", "cum", 7500, 9800, 100, 3000, "rcc concrete", ["Cemora", "Ironwall Cement"]),
      ("TMT reinforcement steel Fe500D", "MT", 62000, 78000, 20, 800, "tmt steel", ["Steelora", "Rodex"]),
      ("Elastomeric bearings", "nos", 9000, 18000, 8, 120, "bridge bearing", ["Flexibear"]),
      ("Pile foundation 1000 mm dia", "m", 14000, 22000, 50, 1500, "pile foundation", [])]),
    ("Building Construction", "Construction", "works", (3e6, 9e8),
     ["Construction of {n}-storey {bldg} at {a}", "Construction of {bldg} building including internal electrification at {a}",
      "Renovation and repair of {bldg} at {a}"],
     [("Brick work in cement mortar 1:6", "cum", 6200, 7800, 100, 4000, "brick work", []),
      ("RCC M25 in slabs and beams", "cum", 7200, 9100, 100, 5000, "rcc concrete", ["Cemora", "Ironwall Cement"]),
      ("Vitrified tile flooring 600x600", "sqm", 1100, 1600, 300, 12000, "vitrified tiles", ["Tilecraft", "Glazo"]),
      ("Aluminium sliding windows", "sqm", 3800, 5200, 50, 1500, "aluminium windows", []),
      ("Acrylic emulsion painting", "sqm", 120, 210, 1000, 40000, "paint", ["Colorama", "Paintwell"])]),
    ("Water Supply Pipeline", "Utilities", "works", (2e6, 5e8),
     ["Laying of DI pipeline for water supply scheme at {a}", "Rural piped water supply scheme for {n} villages in {district} block",
      "Augmentation of water supply distribution network in {a}"],
     [("Supply of DI K-7 pipes 150 mm", "m", 1900, 2700, 500, 30000, "di pipe", ["Ductilon", "Ferroflow"]),
      ("HDPE pipes PE100 110 mm", "m", 420, 690, 1000, 50000, "hdpe pipe", ["Polyflo", "Aquaflo"]),
      ("Sluice valves 150 mm", "nos", 14000, 22000, 10, 200, "sluice valve", ["Valvex", "Flowguard"]),
      ("Submersible pump set 7.5 HP", "nos", 65000, 98000, 2, 40, "submersible pump", ["Hydromax", "Pumpstar"])]),
    ("Electrical Works", "Power", "works", (5e5, 2e8),
     ["Internal and external electrification of {bldg} at {a}", "Installation of HT/LT panels and cabling at {a} substation",
      "Electrical maintenance works at {a}"],
     [("LT XLPE armoured cable 4C x 95 sqmm", "m", 900, 1350, 200, 8000, "lt cable", ["Wirenova", "Cablestar"]),
      ("LT panel 800A with ACB", "nos", 380000, 620000, 1, 10, "lt panel", ["Switchwell", "Panelix"]),
      ("LED luminaire 36W", "nos", 1400, 2300, 50, 3000, "led luminaire", ["Lumora", "Brightway"]),
      ("Earthing with GI pipe electrode", "set", 6500, 9800, 5, 120, "earthing", [])]),
    ("Solar Power Plant EPC", "Energy", "works", (5e6, 9e8),
     ["Design, supply, installation and commissioning of {mw} MW grid-connected solar plant at {a}",
      "Rooftop solar PV system of {kw} kWp on government buildings in {district}"],
     [("Mono PERC solar modules 540 Wp", "Wp", 18, 27, 100000, 5000000, "solar module", ["Suryakiran", "Helion Solar"]),
      ("String inverter 100 kW", "nos", 380000, 560000, 2, 60, "solar inverter", ["Invertek", "Gridsun"]),
      ("Module mounting structure (HDG)", "kg", 95, 140, 10000, 400000, "mounting structure", []),
      ("DC solar cable 4 sqmm", "m", 55, 85, 5000, 200000, "dc cable", ["Wirenova", "Cablestar"])]),
    ("Solar Panels and Inverters", "Energy", "goods", (3e5, 8e7),
     ["Supply of solar PV modules and inverters for {a}", "Procurement of solar street lights for {district} district",
      "Supply of off-grid solar power packs"],
     [("Solar PV module 540 Wp", "nos", 9800, 14500, 20, 3000, "solar module", ["Suryakiran", "Helion Solar"]),
      ("Solar street light 12W with battery", "nos", 14500, 21000, 20, 2000, "solar street light", ["Sunlume", "Helion Solar"]),
      ("On-grid inverter 10 kW", "nos", 52000, 84000, 2, 100, "solar inverter", ["Invertek", "Gridsun"])]),
    ("CCTV and Surveillance", "Security", "goods", (2e5, 6e7),
     ["Supply and installation of CCTV surveillance system at {a}", "City surveillance cameras for {city} smart city",
      "IP camera based surveillance for {bldg}"],
     [("4MP IP bullet camera", "nos", 4200, 7900, 10, 1500, "ip camera", ["Visionguard", "Optiwatch"]),
      ("32-channel NVR", "nos", 38000, 62000, 1, 60, "nvr", ["Visionguard", "Optiwatch"]),
      ("Surveillance HDD 8TB", "nos", 15000, 22000, 2, 120, "hdd", []),
      ("Cat6 cabling with conduit", "m", 85, 140, 500, 40000, "network cable", ["Netline"])]),
    ("Laptops and Desktops", "IT Hardware", "goods", (2e5, 5e7),
     ["Procurement of laptops for {dept}", "Supply of desktop computers with UPS for {bldg}", "Supply of all-in-one PCs for computer labs"],
     [("Laptop i5 16GB 512GB SSD", "nos", 52000, 78000, 5, 1500, "laptop", ["Compunova", "Byteline"]),
      ("Desktop i5 with 21.5in monitor", "nos", 46000, 68000, 5, 1200, "desktop computer", ["Compunova", "Byteline"]),
      ("Online UPS 1 kVA", "nos", 9000, 14000, 5, 1000, "ups", ["Powercell"])]),
    ("Medical Equipment", "Healthcare", "goods", (3e5, 1.2e8),
     ["Supply of medical equipment for {hosp}", "Procurement of ICU ventilators and patient monitors for {hosp}",
      "Supply and installation of CT scan machine at {hosp}"],
     [("ICU ventilator", "nos", 650000, 1250000, 1, 40, "ventilator", ["Medivent", "Carelife"]),
      ("Multipara patient monitor", "nos", 85000, 160000, 2, 120, "patient monitor", ["Medivent", "Vitaltrack"]),
      ("Hospital bed fowler motorised", "nos", 42000, 78000, 10, 400, "hospital bed", ["Carelife"])]),
    ("School Furniture", "Education", "goods", (1e5, 2e7),
     ["Supply of dual desks and benches for government schools in {district}", "Procurement of classroom furniture for {n} schools"],
     [("Dual desk with bench (steel frame)", "nos", 3800, 6400, 50, 8000, "school desk", ["Deskline", "Woodcraft"]),
      ("Teacher table with chair", "set", 6500, 9800, 10, 600, "teacher table", ["Deskline"]),
      ("Steel almirah 78in", "nos", 9800, 14500, 5, 400, "almirah", ["Steelora"])]),
    ("Transformers", "Power", "goods", (5e5, 1.5e8),
     ["Supply of distribution transformers for {discom}", "Procurement of {mva} MVA power transformer for {a} substation"],
     [("Distribution transformer 100 kVA", "nos", 160000, 260000, 5, 300, "distribution transformer", ["Transfora", "Voltrix"]),
      ("Distribution transformer 250 kVA", "nos", 290000, 460000, 2, 150, "distribution transformer", ["Transfora", "Voltrix"]),
      ("Transformer oil", "KL", 85000, 125000, 2, 80, "transformer oil", [])]),
    ("LED Street Lights", "Power", "goods", (2e5, 4e7),
     ["Supply and installation of LED street lights in {city}", "Replacement of conventional street lights with LED in {a}"],
     [("LED street light 90W", "nos", 4200, 7200, 50, 6000, "led street light", ["Lumora", "Brightway"]),
      ("Street light pole 7m GI", "nos", 8500, 14500, 20, 1200, "light pole", [])]),
    ("Ductile Iron Pipes", "Utilities", "goods", (5e5, 1e8),
     ["Supply of DI pipes and specials for {a} water supply project"],
     [("DI K-9 pipe 200 mm", "m", 2600, 3600, 500, 20000, "di pipe", ["Ductilon", "Ferroflow"]),
      ("DI fittings and specials", "MT", 95000, 135000, 2, 80, "di fittings", ["Ductilon"])]),
    ("Transport Vehicles", "Transport", "goods", (1e6, 1.5e8),
     ["Procurement of {n} buses for {dept}", "Supply of ambulances (Type B) for {hosp}", "Supply of garbage tipper vehicles for {city}"],
     [("Diesel bus 52-seater", "nos", 2800000, 4200000, 2, 80, "bus", ["Roadmax"]),
      ("Ambulance Type B", "nos", 1400000, 2100000, 1, 40, "ambulance", ["Roadmax", "Medimove"]),
      ("Tipper vehicle 4.5 cum", "nos", 1600000, 2400000, 1, 30, "tipper", ["Roadmax"])]),
    ("Software Development", "Technology", "services", (5e5, 8e7),
     ["Design, development and maintenance of {sys} for {dept}", "Implementation of e-office and workflow system for {dept}",
      "Development of mobile application for {sys}"],
     [("Software development and implementation", "LS", 1500000, 30000000, 1, 1, "software development", []),
      ("Annual technical support (per year)", "year", 300000, 3000000, 1, 5, "software support", []),
      ("Cloud hosting (per month)", "month", 40000, 300000, 12, 60, "cloud hosting", [])]),
    ("Manpower and Security Services", "Services", "services", (5e5, 6e7),
     ["Hiring of security guards for {bldg}", "Outsourcing of manpower (data entry operators) for {dept}"],
     [("Unarmed security guard (per month)", "month", 18000, 26000, 24, 1500, "security guard", []),
      ("Data entry operator (per month)", "month", 17000, 24000, 24, 1200, "data entry operator", [])]),
    ("Housekeeping and Sanitation", "Services", "services", (3e5, 3e7),
     ["Comprehensive housekeeping services at {bldg}", "Mechanised cleaning services for {hosp}"],
     [("Housekeeping staff (per month)", "month", 15000, 21000, 24, 1500, "housekeeping", []),
      ("Cleaning consumables", "month", 20000, 120000, 12, 36, "cleaning consumables", [])]),
    ("Waste Management", "Environment", "services", (1e6, 1.5e8),
     ["Door-to-door collection and transportation of municipal solid waste in {city}", "Bio-mining of legacy waste at {a} dumpsite"],
     [("Waste collection and transport", "MT", 1400, 2600, 2000, 80000, "waste collection", []),
      ("Bio-mining of legacy waste", "cum", 450, 900, 10000, 400000, "bio-mining", [])]),
    ("Consultancy and DPR", "Services", "services", (3e5, 4e7),
     ["Consultancy services for preparation of DPR for {sys}", "Project management consultancy for {a} development"],
     [("DPR preparation", "LS", 500000, 15000000, 1, 1, "dpr consultancy", []),
      ("Project management consultancy (per month)", "month", 250000, 1500000, 6, 36, "pmc", [])]),
    ("Annual Maintenance Contracts", "Services", "services", (1e5, 1.5e7),
     ["Annual maintenance contract for lifts at {bldg}", "Comprehensive AMC of air conditioners at {bldg}", "AMC of IT hardware at {dept}"],
     [("Lift AMC (per lift per year)", "year", 45000, 90000, 2, 60, "lift amc", []),
      ("AC AMC (per unit per year)", "year", 3500, 7500, 10, 600, "ac amc", [])]),
    ("Printing Services", "Services", "services", (1e5, 1e7),
     ["Printing and supply of textbooks for {dept}", "Printing of answer sheets and stationery for {dept}"],
     [("Printing of textbooks (per copy)", "nos", 28, 75, 10000, 900000, "printing", []),
      ("Answer booklets 32 pages", "nos", 6, 14, 20000, 2000000, "answer booklet", [])]),
]

CENTRAL_BUYERS = [
    ("Central Public Works Department", "department", "CPWD", ["cppp", "gem"]),
    ("National Highways Authority of India", "agency", "NHAI", ["cppp"]),
    ("National Highways and Infrastructure Development Corporation", "psu", "NHIDCL", ["cppp"]),
    ("Military Engineer Services", "department", "MES", ["defproc"]),
    ("Border Roads Organisation", "agency", "BRO", ["defproc", "cppp"]),
    ("Northern Railway", "department", "NR", ["ireps"]),
    ("Central Railway", "department", "CR", ["ireps"]),
    ("Eastern Railway", "department", "ER", ["ireps"]),
    ("South Central Railway", "department", "SCR", ["ireps"]),
    ("Kendriya Vidyalaya Sangathan", "agency", "KVS", ["gem", "cppp"]),
    ("All India Institute of Medical Sciences", "agency", "AIIMS", ["gem", "cppp"]),
    ("NTPC Limited", "psu", "NTPC", ["etenders", "gem"]),
    ("Coal India Limited", "psu", "CIL", ["etenders"]),
    ("Bharat Heavy Electricals Limited", "psu", "BHEL", ["etenders", "gem"]),
    ("Power Grid Corporation of India", "psu", "POWERGRID", ["etenders"]),
    ("Indian Oil Corporation Limited", "psu", "IOCL", ["etenders", "gem"]),
    ("Airports Authority of India", "psu", "AAI", ["etenders"]),
    ("National Informatics Centre", "agency", "NIC", ["gem"]),
]

STATE_PORTALS = {
    "West Bengal": "wbtenders", "Maharashtra": "mahatenders", "Uttar Pradesh": "uptenders", "Tamil Nadu": "tntenders",
    "Karnataka": "kppp", "Rajasthan": "rajtenders", "Gujarat": "nprocure", "Bihar": "eprocbihar", "Odisha": "tendersodisha",
    "Madhya Pradesh": "mptenders", "Telangana": "tstenders", "Kerala": "etenderskerala", "Punjab": "eprocpunjab",
    "Haryana": "etendersharyana", "Assam": "assamtenders", "Chhattisgarh": "cgeprocurement", "Jharkhand": "jharkhandtenders",
    "Delhi": "govtprocurementdelhi", "Andhra Pradesh": "apeprocurement", "Uttarakhand": "uktenders",
}
STATE_DEPTS = [
    ("Public Works Department", "department", ["Road Construction", "Bridge and Culvert Works", "Building Construction", "Electrical Works"]),
    ("Public Health Engineering Department", "department", ["Water Supply Pipeline", "Ductile Iron Pipes"]),
    ("Rural Development Department", "department", ["Road Construction", "Water Supply Pipeline", "Building Construction"]),
    ("Health and Family Welfare Department", "department", ["Medical Equipment", "Transport Vehicles", "Housekeeping and Sanitation"]),
    ("School Education Department", "department", ["School Furniture", "Laptops and Desktops", "Printing Services"]),
    ("Power Distribution Company", "psu", ["Transformers", "Electrical Works", "LED Street Lights", "Solar Power Plant EPC"]),
    ("Urban Development Department", "department", ["LED Street Lights", "Waste Management", "CCTV and Surveillance", "Road Construction"]),
    ("Renewable Energy Development Agency", "agency", ["Solar Panels and Inverters", "Solar Power Plant EPC"]),
    ("Information Technology Department", "department", ["Software Development", "Laptops and Desktops", "CCTV and Surveillance"]),
    ("Police Department", "department", ["CCTV and Surveillance", "Transport Vehicles", "Manpower and Security Services"]),
]
CENTRAL_CATS = {
    "CPWD": ["Building Construction", "Electrical Works", "Annual Maintenance Contracts", "Housekeeping and Sanitation"],
    "NHAI": ["Road Construction", "Bridge and Culvert Works", "Consultancy and DPR"],
    "NHIDCL": ["Road Construction", "Bridge and Culvert Works"],
    "MES": ["Building Construction", "Electrical Works", "Water Supply Pipeline"],
    "BRO": ["Road Construction", "Bridge and Culvert Works", "Transport Vehicles"],
    "NR": ["Electrical Works", "Building Construction", "Housekeeping and Sanitation", "Laptops and Desktops"],
    "CR": ["Electrical Works", "Building Construction", "Laptops and Desktops", "Manpower and Security Services"],
    "ER": ["Electrical Works", "Building Construction", "Housekeeping and Sanitation"],
    "SCR": ["Electrical Works", "Laptops and Desktops", "Annual Maintenance Contracts"],
    "KVS": ["School Furniture", "Laptops and Desktops", "Building Construction"],
    "AIIMS": ["Medical Equipment", "Housekeeping and Sanitation", "Manpower and Security Services"],
    "NTPC": ["Solar Power Plant EPC", "Transformers", "Electrical Works", "Consultancy and DPR"],
    "CIL": ["Transport Vehicles", "Electrical Works", "Manpower and Security Services"],
    "BHEL": ["Transformers", "Electrical Works", "Software Development"],
    "POWERGRID": ["Transformers", "Electrical Works", "Solar Power Plant EPC"],
    "IOCL": ["Building Construction", "Electrical Works", "Annual Maintenance Contracts"],
    "AAI": ["Building Construction", "CCTV and Surveillance", "Electrical Works"],
    "NIC": ["Software Development", "Laptops and Desktops", "Consultancy and DPR"],
}
STATE_WEIGHTS = {
    "Uttar Pradesh": 14, "Maharashtra": 12, "West Bengal": 9, "Tamil Nadu": 8, "Karnataka": 7, "Rajasthan": 7, "Gujarat": 7,
    "Bihar": 6, "Madhya Pradesh": 6, "Odisha": 5, "Telangana": 5, "Kerala": 4, "Punjab": 3, "Haryana": 4, "Assam": 3,
    "Chhattisgarh": 3, "Jharkhand": 3, "Delhi": 4, "Andhra Pradesh": 5, "Uttarakhand": 2,
}

NAME_A = ["Sahyadri", "Ganga", "Vindhya", "Narmada", "Kaveri", "Aravali", "Konark", "Deccan", "Himgiri", "Satpura", "Brahmaputra",
          "Indus", "Malabar", "Coromandel", "Shivalik", "Nilgiri", "Tapti", "Mahanadi", "Godavari", "Krishna", "Chambal", "Sabarmati",
          "Teesta", "Kosi", "Ajanta", "Ellora", "Hampi", "Sanchi", "Nalanda", "Vikram", "Arjun", "Pragati", "Unnati", "Samarth", "Navyug",
          "Shakti", "Prakash", "Sunrise", "Silverline", "Bluestone", "Greenfield", "Trident", "Pinnacle", "Apex", "Zenith", "Orbit", "Vertex"]
NAME_B = {
    "works": ["Infracon", "Buildtech", "Constructions", "Infraprojects", "Engineers", "Builders", "Civil Works", "Projects"],
    "goods": ["Traders", "Enterprises", "Industries", "Supplies", "Technologies", "Electricals", "Systems", "Solutions"],
    "services": ["Services", "Facility Management", "Consultants", "Infotech", "Softech", "Manpower Services", "Associates"],
}
SUFFIX = ["Pvt Ltd", "Private Limited", "Limited", "LLP", "", "& Co"]
RIVERS = ["Damodar", "Mahanadi", "Krishna", "Godavari", "Kosi", "Sone", "Tapi", "Bhima", "Ghaghara", "Teesta"]
BLDGS = ["district hospital", "government degree college", "court complex", "administrative building", "community health centre",
         "staff quarters", "model school", "police station", "office complex", "girls hostel"]
SYSTEMS = ["citizen services portal", "land records management system", "grievance redressal system", "e-procurement module",
           "hospital management information system", "integrated command and control centre", "student information system"]
DOC_SETS = {
    "works": [("NIT.pdf", "nit"), ("Tender_Document.pdf", "rfp"), ("BOQ.xls", "boq"), ("Drawings.zip", "spec")],
    "goods": [("Bid_Document.pdf", "rfp"), ("Technical_Specification.pdf", "spec"), ("BOQ.xls", "boq")],
    "services": [("RFP.pdf", "rfp"), ("Scope_of_Work.pdf", "spec"), ("Financial_Bid.xls", "boq")],
}
REQ_DOCS = [
    ("Company registration / incorporation certificate", "PREQUAL"), ("GST registration certificate", "PREQUAL"),
    ("PAN card", "PREQUAL"), ("Audited balance sheets (last 3 FY)", "PREQUAL"), ("Experience certificates of similar works", "TECHNICAL"),
    ("EMD / bid security or MSE exemption certificate", "FEE"), ("Technical bid", "TECHNICAL"), ("Price bid / BOQ", "FINANCE"),
    ("Affidavit of non-blacklisting", "PREQUAL"), ("Power of attorney", "PREQUAL"),
]


class SyntheticConnector(BaseConnector):
    info = ConnectorInfo(
        key="synthetic", name="Synthetic demo dataset", official_source="Generated locally — not a real source",
        access_method="In-process generator", scope="india", data_origin="synthetic", enabled=True, verified=True,
        notes="Fictional tenders for development and demos. Always badged 'Demo data'. Never used for alerts unless opted in.",
        schedule_minutes=0,
    )

    def __init__(self, count: int = 3000, global_count: int = 150, seed: int = 42, today: datetime | None = None):
        self.count, self.global_count, self.seed = count, global_count, seed
        self.today = today or datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
        self.rnd = random.Random(seed)
        self._bidders = self._make_bidders()

    # ---------- reference entities ----------
    def _make_bidders(self) -> list[dict]:
        r = random.Random(self.seed + 1)
        out, seen = [], set()
        cats_by_type: dict[str, list[str]] = {}
        for c in CATEGORIES:
            cats_by_type.setdefault(c[2], []).append(c[0])
        states = list(STATE_WEIGHTS)
        while len(out) < 180:
            ptype = r.choices(["works", "goods", "services"], [5, 4, 2])[0]
            name = f"{r.choice(NAME_A)} {r.choice(NAME_B[ptype])} {r.choice(SUFFIX)}".strip()
            if normalize_company(name) in seen:
                continue
            seen.add(normalize_company(name))
            specs = r.sample(cats_by_type[ptype], k=min(len(cats_by_type[ptype]), r.randint(1, 3)))
            home = r.choices(states, weights=[STATE_WEIGHTS[s] for s in states])[0]
            reach = {home} | set(r.sample(states, k=r.choice([0, 1, 2, 4, 8])))
            out.append({"name": name, "ptype": ptype, "specs": specs, "home": home, "reach": reach,
                        "msme": r.random() < 0.55, "aggr": r.uniform(0.86, 1.06), "skill": r.random()})
        return out

    def _buyers(self) -> list[tuple]:
        out = []
        for name, kind, short, portals in CENTRAL_BUYERS:
            out.append((name, kind, short, None, portals, CENTRAL_CATS[short], 3))
        for state, w in STATE_WEIGHTS.items():
            sp = STATE_PORTALS.get(state, "cppp")
            for dname, kind, cats in STATE_DEPTS:
                nm = f"{dname}, {state}" if dname != "Power Distribution Company" else f"{state} Power Distribution Company"
                portals = [sp, "gem"] if any(c for c in cats if dict((x[0], x[2]) for x in CATEGORIES)[c] == "goods") else [sp]
                out.append((nm, kind, None, state, portals, cats, w / 4))
            cities = [c for c, s in CITIES.items() if s == state][:2]
            for c in cities:
                out.append((f"Municipal Corporation of {c}", "local_body", None, state, [sp, "gem"],
                            ["Road Construction", "Waste Management", "LED Street Lights", "Water Supply Pipeline", "CCTV and Surveillance"], w / 5))
        return out

    # ---------- generation ----------
    def fetch(self, since=None, limit=None) -> Iterator[RawRecord]:
        n = self.count if limit is None else min(self.count, limit)
        buyers = self._buyers()
        weights = [b[6] for b in buyers]
        cat_index = {c[0]: c for c in CATEGORIES}
        for i in range(n):
            b = self.rnd.choices(buyers, weights=weights)[0]
            cat = cat_index[self.rnd.choice(b[5])]
            yield RawRecord(source_id=f"syn-{i}", payload={"i": i, "buyer": b, "cat": cat})
        g = self.global_count if limit is None else min(self.global_count, max(0, limit - n))
        for j in range(g):
            yield RawRecord(source_id=f"syn-g-{j}", payload={"global": True, "j": j})

    def normalize(self, raw: RawRecord) -> TenderIn | None:
        p = raw.payload
        if p.get("global"):
            return self._global(p["j"])
        return self._india(p["i"], p["buyer"], p["cat"])

    def _dates(self, r: random.Random) -> tuple[datetime, datetime, str]:
        # 70% of tenders published in the last 12 months, skewed to recent; ~22% still open.
        age_days = r.randint(0, 45) if r.random() < 0.22 else int(r.triangular(0, 560, 150))
        published = self.today - timedelta(days=age_days, hours=r.randint(0, 20))
        window = r.choice([10, 14, 15, 21, 21, 28, 30, 35, 45, 60, 75])
        closing = published + timedelta(days=window, hours=15)
        if closing > self.today:
            status = "active"
        else:
            since_close = (self.today - closing).days
            roll = r.random()
            if roll < 0.04:
                status = "cancelled"
            elif since_close < 40:
                status = "under_evaluation" if roll < 0.85 else "closed"
            elif since_close < 120:
                status = "awarded" if roll < 0.62 else ("under_evaluation" if roll < 0.85 else "closed")
            else:
                status = "awarded" if roll < 0.8 else "closed"
        return published, closing, status

    def _fill(self, template: str, state: str | None, r: random.Random) -> str:
        local = [c for c, s in CITIES.items() if s == state] or list(CITIES)
        city = r.choice(local)
        others = [c for c in local if c != city]
        other = r.choice(others) if others else r.choice(["the district headquarters", "the block headquarters", "the state highway junction"])
        return template.format(
            km=r.choice([3.2, 5, 7.5, 12, 18.4, 24, 32]), a=city, b=other, pkg=f"{r.randint(1, 40):02d}",
            river=r.choice(RIVERS), n=r.randint(2, 12), bldg=r.choice(BLDGS), district=city, city=city,
            dept=r.choice(["the district administration", "the directorate", "the zonal office", "the state secretariat"]),
            hosp=r.choice(["the district hospital", "the medical college hospital", "the trauma centre"]), sys=r.choice(SYSTEMS),
            mw=r.choice([1, 2, 5, 10, 25, 50]), kw=r.choice([50, 100, 250, 500]), mva=r.choice([10, 20, 31.5, 50]),
            discom="the power distribution company",
        ), city

    def _india(self, i: int, buyer: tuple, cat: tuple) -> TenderIn:
        r = random.Random(self.seed * 100003 + i)
        bname, bkind, bshort, bstate, portals, _cats, _w = buyer
        cname, industry, ptype, (vlo, vhi), titles, boq_t = cat
        state = bstate or r.choices(list(STATE_WEIGHTS), weights=list(STATE_WEIGHTS.values()))[0]
        title, city = self._fill(r.choice(titles), state, r)
        published, closing, status = self._dates(r)
        portal = r.choice(portals)
        if ptype == "goods" and "gem" in portals and r.random() < 0.6:
            portal = "gem"

        # BOQ
        items = r.sample(boq_t, k=min(len(boq_t), r.randint(2, len(boq_t))))
        boq, est_total = [], 0.0
        target = math.exp(r.uniform(math.log(vlo), math.log(vhi)))
        raw_total = 0.0
        tmp = []
        for k, (desc, unit, rlo, rhi, qlo, qhi, pkey, makes) in enumerate(items, 1):
            rate = round(r.uniform(rlo, rhi), 2)
            qty = r.uniform(qlo, qhi)
            tmp.append([k, desc, unit, rate, qty, pkey, makes])
            raw_total += rate * qty
        scale = target / raw_total if raw_total else 1
        for k, desc, unit, rate, qty, pkey, makes in tmp:
            q2 = max(1, round(qty * scale)) if unit not in ("LS",) else 1
            amt = round(rate * q2, 2)
            est_total += amt
            boq.append(BoqIn(line_no=str(k), description=desc, quantity=q2, unit=unit, estimated_rate=rate,
                             estimated_amount=amt, product_key=pkey, approved_makes=list(makes)))
        value = round(est_total, -3)
        show_value = r.random() > 0.12
        emd = round(value * r.choice([0.01, 0.02, 0.02, 0.025]), -2) if r.random() > 0.15 else None
        fee = r.choice([0, 0, 500, 1000, 1180, 2000, 5000, 10000]) if portal != "gem" else 0
        year = published.year
        if portal == "gem":
            sid = f"GEM/{year}/B/{5000000 + i * 37 % 1000000}"
        else:
            org = (bshort or "".join(w[0] for w in bname.split() if w[0].isalpha())[:5]).upper()
            sid = f"{year}_{org}_{100000 + i}_1"
        turnover_pct = r.choice([20, 30, 30, 40, 50])
        exp_pct = r.choice([30, 35, 40, 50])
        years = r.choice([3, 3, 5, 5, 7])
        certs = r.sample(["ISO 9001:2015", "BIS certification", "ISO 14001", "CMMI Level 3", "OEM authorisation", "Electrical contractor licence", "ISO 27001"], k=r.randint(0, 2))
        elig = (
            f"Average annual turnover of at least {turnover_pct}% of the estimated cost during the last 3 financial years. "
            f"Experience of having completed at least one similar work of value not less than {exp_pct}% of the estimated cost in the last {years} years. "
            + (f"Bidder must hold: {', '.join(certs)}. " if certs else "")
            + ("MSEs registered with Udyam are exempted from EMD as per policy. " if r.random() < 0.6 else "")
            + ("Bidders from countries sharing a land border with India must be registered with the competent authority. " if r.random() < 0.3 else "")
        )
        req = [{"name": n, "group": g, "mandatory": True} for n, g in r.sample(REQ_DOCS, k=r.randint(5, 9))]
        docs = [DocumentIn(name=n, url=f"{DEMO_HOST}/docs/{sid.replace('/', '-')}/{n}", doc_type=t, size_bytes=r.randint(80_000, 9_000_000),
                           is_mandatory=t in ("nit", "rfp", "boq")) for n, t in DOC_SETS[ptype]]
        corr = []
        if r.random() < 0.15:
            new_close = closing + timedelta(days=r.choice([7, 10, 14]))
            corr.append(CorrigendumIn(published_date=closing - timedelta(days=2), title="Corrigendum 1: extension of bid submission date",
                                      changes=[{"field": "closing_date", "before": closing.isoformat(), "after": new_close.isoformat()}]))
            closing = new_close
            if closing > self.today:
                status = "active"
        description = f"{title}. {cname} procurement by {bname}. " + " ".join(b.description for b in boq[:3])
        result = self._result(r, value, boq, cname, ptype, state, status, closing) if status in ("awarded", "under_evaluation") else None

        return TenderIn(
            source_portal=portal, source_tender_id=sid, reference_number=f"{(bshort or 'DEPT')}/{cname[:4].upper()}/{year}/{i % 997}",
            title=title, description=description, organisation=bname, organisation_kind=bkind,
            parent_organisation=None, department=r.choice(["Division I", "Division II", "Circle Office", "Head Office", "Zonal Office", None]),
            state=state, city=city, country="India", scope="india", category=cname, industry=industry, procurement_type=ptype,
            tender_type=r.choices(["open", "limited", "single", "eoi", "rfq"], [80, 8, 2, 5, 5])[0],
            form_of_contract=r.choice(["Item Rate", "Percentage", "Lump-sum", "Supply"]) if ptype != "services" else "Service Contract",
            estimated_value=value if show_value else None, emd=emd, tender_fee=fee,
            published_date=published, closing_date=closing, bid_opening_date=closing + timedelta(days=1),
            pre_bid_date=published + timedelta(days=min(5, (closing - published).days // 2)) if r.random() < 0.5 else None,
            period_of_work_days=r.choice([30, 60, 90, 180, 270, 365, 540, 730]), bid_validity_days=r.choice([90, 120, 180]),
            status=status, eligibility=elig,
            scope_of_work=f"{title}. The work includes: " + "; ".join(f"{b.description} ({b.quantity:g} {b.unit})" for b in boq) + ".",
            required_documents=req, documents=docs, source_url=f"{DEMO_HOST}/tender/{sid.replace('/', '-')}",
            data_origin="synthetic", last_updated=published, boq=boq, corrigenda=corr, result=result,
        )

    def _result(self, r, value, boq, cname, ptype, state, status, closing) -> ResultIn:
        pool = [b for b in self._bidders if cname in b["specs"] and (state in b["reach"])]
        if len(pool) < 3:
            pool = [b for b in self._bidders if cname in b["specs"]] or [b for b in self._bidders if b["ptype"] == ptype]
        k = min(len(pool), max(2, int(r.triangular(2, 9, 4))))
        chosen = r.sample(pool, k=k)
        bids = []
        for b in chosen:
            tech_ok = r.random() > 0.12 * (1.2 - b["skill"])
            factor = b["aggr"] * r.uniform(0.9, 1.1)
            price = round(value * factor, -2) if value else None
            unit_prices = {it.line_no: round((it.estimated_rate or 0) * factor * r.uniform(0.95, 1.05), 2) for it in boq}
            bids.append({"b": b, "tech": tech_ok, "price": price, "unit": unit_prices})
        qualified = sorted([x for x in bids if x["tech"]], key=lambda x: x["price"] or 0)
        if not qualified:
            bids[0]["tech"] = True
            qualified = [bids[0]]
        complete = r.random() > 0.15
        out = []
        for x in bids:
            if x["tech"]:
                rank = qualified.index(x) + 1
                if status == "awarded":
                    outcome = "won" if rank == 1 else "lost"
                else:
                    outcome = "pending"
                fin = "evaluated" if status == "awarded" else "unknown"
            else:
                rank, outcome, fin = None, "tech_rejected", "unknown"
            if not complete and outcome == "lost" and r.random() < 0.5:
                outcome = "pending"
            out.append(BidIn(bidder=x["b"]["name"], state=x["b"]["home"], business_category=", ".join(x["b"]["specs"]),
                             is_msme=x["b"]["msme"], quoted_price=x["price"] if x["tech"] else None, rank=rank,
                             technical_status="qualified" if x["tech"] else "rejected", financial_status=fin, outcome=outcome,
                             rejection_reason=None if x["tech"] else r.choice(["Experience certificate not as per requirement",
                                                                                "Turnover below threshold", "EMD not submitted", "Technical non-compliance"]),
                             boq_unit_prices=x["unit"] if x["tech"] else {}))
        awarded_at = closing + timedelta(days=r.randint(25, 110)) if status == "awarded" else None
        if awarded_at and awarded_at > self.today:
            awarded_at = self.today - timedelta(days=1)
        return ResultIn(
            stage="awarded" if status == "awarded" else "technical_evaluation",
            technical_opened_at=closing + timedelta(days=1), financial_opened_at=closing + timedelta(days=r.randint(10, 40)) if status == "awarded" else None,
            awarded_at=awarded_at, awarded_value=qualified[0]["price"] if status == "awarded" else None,
            aoc_reference=f"AOC/{closing.year}/{r.randint(1000, 9999)}" if status == "awarded" else None,
            outcome_complete=complete and status == "awarded",
            documents=[{"name": "Technical evaluation summary", "kind": "tech_eval"}] + ([{"name": "Financial bid opening summary", "kind": "fin_eval"},
                                                                                          {"name": "Award of contract", "kind": "aoc"}] if status == "awarded" else []),
            bids=out,
        )

    def _global(self, j: int) -> TenderIn:
        r = random.Random(self.seed * 7919 + j)
        countries = ["Bangladesh", "Nepal", "Sri Lanka", "Kenya", "Tanzania", "Nigeria", "Ghana", "Uganda", "Ethiopia", "Vietnam", "Philippines", "Bhutan", "Maldives", "Rwanda"]
        sectors = ["Transport", "Energy", "Water", "Health", "Education", "Agriculture", "ICT", "Urban Development"]
        agencies = [("World Bank", "worldbank"), ("Asian Development Bank", "adb"), ("United Nations (UNGM)", "ungm"), ("African Development Bank", "afdb")]
        country = r.choice(countries)
        sector = r.choice(sectors)
        agency, code = r.choice(agencies)
        published, closing, status = self._dates(r)
        status = "active" if status == "active" else ("closed" if status != "awarded" else "awarded")
        what = {"Transport": "rehabilitation of feeder roads", "Energy": "supply of solar mini-grid equipment", "Water": "construction of water treatment plant",
                "Health": "supply of medical consumables", "Education": "construction of classrooms", "Agriculture": "irrigation canal lining",
                "ICT": "supply of networking equipment", "Urban Development": "drainage improvement works"}[sector]
        value = round(math.exp(r.uniform(math.log(5e4), math.log(4e7))), -3)
        return TenderIn(
            source_portal=code, source_tender_id=f"SYN-{code.upper()}-{j:05d}", title=f"{country}: {what.capitalize()} (Package {r.randint(1, 12)})",
            description=f"Demo global opportunity in the {sector.lower()} sector financed by {agency}.", organisation=f"Ministry of {sector}, {country}",
            organisation_kind="ministry", country=country, scope="global", category=sector, industry=sector,
            procurement_type=r.choice(["works", "goods", "services"]), tender_type=r.choice(["open", "rfq", "eoi"]),
            estimated_value=value if r.random() > 0.3 else None, currency="USD", published_date=published, closing_date=closing, status=status,
            funding_agency=agency, sector=sector, source_url=f"{DEMO_HOST}/global/{code}/{j}", data_origin="synthetic", last_updated=published,
        )
