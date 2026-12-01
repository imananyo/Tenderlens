"""Indian states/UTs, major cities and a hex-tile grid layout used by the UI map."""

STATES: list[str] = [
    "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh", "Goa", "Gujarat", "Haryana",
    "Himachal Pradesh", "Jharkhand", "Karnataka", "Kerala", "Madhya Pradesh", "Maharashtra", "Manipur",
    "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana",
    "Tripura", "Uttar Pradesh", "Uttarakhand", "West Bengal", "Andaman and Nicobar Islands", "Chandigarh",
    "Dadra and Nagar Haveli and Daman and Diu", "Delhi", "Jammu and Kashmir", "Ladakh", "Lakshadweep", "Puducherry",
]

STATE_ALIASES: dict[str, str] = {
    "up": "Uttar Pradesh", "u.p.": "Uttar Pradesh", "mp": "Madhya Pradesh", "m.p.": "Madhya Pradesh",
    "wb": "West Bengal", "bengal": "West Bengal", "tn": "Tamil Nadu", "ap": "Andhra Pradesh", "j&k": "Jammu and Kashmir",
    "jammu & kashmir": "Jammu and Kashmir", "jammu and kashmir": "Jammu and Kashmir", "orissa": "Odisha", "new delhi": "Delhi",
    "uttaranchal": "Uttarakhand", "pondicherry": "Puducherry", "hp": "Himachal Pradesh",
}

CITIES: dict[str, str] = {
    "Kolkata": "West Bengal", "Howrah": "West Bengal", "Durgapur": "West Bengal", "Siliguri": "West Bengal",
    "Mumbai": "Maharashtra", "Pune": "Maharashtra", "Nagpur": "Maharashtra", "Nashik": "Maharashtra", "Thane": "Maharashtra",
    "Chennai": "Tamil Nadu", "Coimbatore": "Tamil Nadu", "Madurai": "Tamil Nadu",
    "Bengaluru": "Karnataka", "Mysuru": "Karnataka", "Hubballi": "Karnataka",
    "Hyderabad": "Telangana", "Warangal": "Telangana",
    "Visakhapatnam": "Andhra Pradesh", "Vijayawada": "Andhra Pradesh",
    "Lucknow": "Uttar Pradesh", "Kanpur": "Uttar Pradesh", "Varanasi": "Uttar Pradesh", "Noida": "Uttar Pradesh", "Prayagraj": "Uttar Pradesh",
    "Patna": "Bihar", "Gaya": "Bihar", "Ranchi": "Jharkhand", "Dhanbad": "Jharkhand", "Jamshedpur": "Jharkhand",
    "Bhubaneswar": "Odisha", "Cuttack": "Odisha", "Raipur": "Chhattisgarh", "Bilaspur": "Chhattisgarh",
    "Bhopal": "Madhya Pradesh", "Indore": "Madhya Pradesh", "Jabalpur": "Madhya Pradesh",
    "Jaipur": "Rajasthan", "Jodhpur": "Rajasthan", "Udaipur": "Rajasthan", "Kota": "Rajasthan",
    "Ahmedabad": "Gujarat", "Surat": "Gujarat", "Vadodara": "Gujarat", "Rajkot": "Gujarat", "Gandhinagar": "Gujarat",
    "Chandigarh": "Chandigarh", "Ludhiana": "Punjab", "Amritsar": "Punjab", "Gurugram": "Haryana", "Faridabad": "Haryana",
    "Dehradun": "Uttarakhand", "Shimla": "Himachal Pradesh", "Srinagar": "Jammu and Kashmir", "Jammu": "Jammu and Kashmir",
    "Guwahati": "Assam", "Thiruvananthapuram": "Kerala", "Kochi": "Kerala", "Kozhikode": "Kerala", "Panaji": "Goa",
    "Agartala": "Tripura", "Shillong": "Meghalaya", "Imphal": "Manipur", "Aizawl": "Mizoram", "Kohima": "Nagaland",
    "Gangtok": "Sikkim", "Itanagar": "Arunachal Pradesh", "New Delhi": "Delhi", "Puducherry": "Puducherry",
}

# Hex tile grid (col, row) loosely following India's geography; original layout.
TILE_GRID: dict[str, tuple[int, int]] = {
    "Ladakh": (3, 0), "Jammu and Kashmir": (2, 1), "Himachal Pradesh": (3, 2), "Punjab": (2, 2), "Chandigarh": (2, 3),
    "Uttarakhand": (4, 3), "Haryana": (3, 3), "Delhi": (3, 4), "Rajasthan": (1, 4), "Uttar Pradesh": (4, 4),
    "Bihar": (6, 4), "Sikkim": (7, 3), "Arunachal Pradesh": (10, 3), "Assam": (9, 4), "Nagaland": (10, 4),
    "Meghalaya": (8, 4), "Manipur": (10, 5), "Mizoram": (9, 6), "Tripura": (8, 5), "West Bengal": (7, 5),
    "Jharkhand": (6, 5), "Gujarat": (0, 5), "Madhya Pradesh": (3, 5), "Chhattisgarh": (5, 6), "Odisha": (6, 6),
    "Dadra and Nagar Haveli and Daman and Diu": (0, 6), "Maharashtra": (2, 6), "Telangana": (4, 7), "Goa": (1, 8),
    "Karnataka": (2, 8), "Andhra Pradesh": (4, 8), "Kerala": (2, 9), "Tamil Nadu": (3, 9), "Puducherry": (4, 9),
    "Lakshadweep": (0, 9), "Andaman and Nicobar Islands": (8, 9),
}


def match_state(token: str) -> str | None:
    t = token.strip().lower()
    for s in STATES:
        if s.lower() == t:
            return s
    return STATE_ALIASES.get(t)
