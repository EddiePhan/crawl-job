import re
from logger import get_logger

log = get_logger("location")

# Canonical city name mappings (Vietnamese variants → English canonical)
CITY_MAP: dict[str, str] = {
    # Ho Chi Minh
    "hồ chí minh": "Ho Chi Minh",
    "ho chi minh": "Ho Chi Minh",
    "tp.hcm": "Ho Chi Minh",
    "tp hcm": "Ho Chi Minh",
    "tphcm": "Ho Chi Minh",
    "hcm": "Ho Chi Minh",
    "sài gòn": "Ho Chi Minh",
    "sai gon": "Ho Chi Minh",
    "ho chi minh city": "Ho Chi Minh",
    "thành phố hồ chí minh": "Ho Chi Minh",
    # Ha Noi
    "hà nội": "Ha Noi",
    "ha noi": "Ha Noi",
    "hanoi": "Ha Noi",
    # Da Nang
    "đà nẵng": "Da Nang",
    "da nang": "Da Nang",
    "danang": "Da Nang",
    # Hai Phong
    "hải phòng": "Hai Phong",
    "hai phong": "Hai Phong",
    # Can Tho
    "cần thơ": "Can Tho",
    "can tho": "Can Tho",
    # Binh Duong
    "bình dương": "Binh Duong",
    "binh duong": "Binh Duong",
    # Dong Nai
    "đồng nai": "Dong Nai",
    "dong nai": "Dong Nai",
    # Bac Ninh
    "bắc ninh": "Bac Ninh",
    "bac ninh": "Bac Ninh",
    # Quang Ninh
    "quảng ninh": "Quang Ninh",
    "quang ninh": "Quang Ninh",
    # Hung Yen
    "hưng yên": "Hung Yen",
    "hung yen": "Hung Yen",
    # Thai Nguyen
    "thái nguyên": "Thai Nguyen",
    "thai nguyen": "Thai Nguyen",
    # Vung Tau
    "vũng tàu": "Vung Tau",
    "vung tau": "Vung Tau",
    "bà rịa - vũng tàu": "Vung Tau",
    # Nha Trang
    "nha trang": "Nha Trang",
    "khánh hòa": "Nha Trang",
    # Hue
    "huế": "Hue",
    "hue": "Hue",
    "thừa thiên huế": "Hue",
    # Long An
    "long an": "Long An",
    # Vinh Phuc
    "vĩnh phúc": "Vinh Phuc",
    "vinh phuc": "Vinh Phuc",
    # Special
    "remote": "Remote",
    "all cities": "All Cities",
    "toàn quốc": "All Cities",
    "tất cả": "All Cities",
}


def normalize_location(raw: str) -> list[str]:
    """Normalize a location string into canonical city names.

    Args:
        raw: Raw location string, potentially containing multiple cities
             separated by commas, " - ", etc.

    Returns:
        List of canonical city names. Empty list if no match found.
    """
    if not raw or not raw.strip():
        return []

    text = raw.strip()

    # Remove common prefixes/suffixes
    text = re.sub(r'\(mới\)', '', text, flags=re.IGNORECASE)
    text = re.sub(r'\(new\)', '', text, flags=re.IGNORECASE)

    # Split by common delimiters
    parts = re.split(r'[,;/]|\s-\s|\svà\s|\sand\s', text)

    cities = []
    for part in parts:
        part = part.strip().lower()
        if not part:
            continue

        # Direct lookup
        if part in CITY_MAP:
            canonical = CITY_MAP[part]
            if canonical not in cities:
                cities.append(canonical)
            continue

        # Substring match - check if any known city name is contained
        matched = False
        for key, canonical in CITY_MAP.items():
            if key in part or part in key:
                if canonical not in cities:
                    cities.append(canonical)
                matched = True
                break

        if not matched and len(part) > 2:
            # Keep the original if we can't normalize it
            # Capitalize first letter of each word
            original = " ".join(w.capitalize() for w in part.split())
            if original not in cities:
                cities.append(original)

    return cities


def get_primary_city(raw: str) -> str:
    """Get the first/primary city from a location string."""
    cities = normalize_location(raw)
    return cities[0] if cities else raw.strip() if raw else "Vietnam"
