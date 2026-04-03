import re
from dataclasses import dataclass
from typing import Optional

from logger import get_logger

log = get_logger("salary")

# VND per USD (approximate, configurable)
USD_TO_VND = 25_000


@dataclass
class SalaryRange:
    """Normalized salary range."""
    min_vnd: Optional[int] = None
    max_vnd: Optional[int] = None
    currency: str = "VND"
    raw: str = ""
    is_negotiable: bool = False


def parse_salary(raw: str) -> SalaryRange:
    """Parse Vietnamese salary strings into a normalized SalaryRange.

    Handles formats like:
    - "10 - 15 triệu"
    - "Trên 20 triệu", "Tren 20 trieu"
    - "Dưới 10 triệu"
    - "$1000 - $2000", "$1,000 - $2,000"
    - "1000 - 2000 USD"
    - "18tr-25tr /tháng"
    - "Thỏa thuận", "Thoả thuận", "Thương lượng", "Negotiate", "Competitive"
    - "Lương: Cạnh tranh"
    - "Từ 10tr ₫/tháng"
    """
    if not raw or not raw.strip():
        return SalaryRange(raw=raw)

    text = raw.strip()
    result = SalaryRange(raw=text)

    # Check for negotiable/competitive
    negotiable_patterns = [
        r"thỏa\s*thuận", r"thoả\s*thuận", r"thương\s*lượng",
        r"negotiate", r"competitive", r"cạnh\s*tranh",
        r"hấp\s*dẫn", r"theo\s*năng\s*lực",
    ]
    for pattern in negotiable_patterns:
        if re.search(pattern, text, re.IGNORECASE):
            result.is_negotiable = True
            return result

    # Try USD patterns first
    usd_match = re.search(
        r'\$\s*([\d,]+(?:\.\d+)?)\s*(?:-|–|đến|to)\s*\$\s*([\d,]+(?:\.\d+)?)',
        text
    )
    if usd_match:
        min_usd = float(usd_match.group(1).replace(",", ""))
        max_usd = float(usd_match.group(2).replace(",", ""))
        result.min_vnd = int(min_usd * USD_TO_VND)
        result.max_vnd = int(max_usd * USD_TO_VND)
        result.currency = "USD"
        return result

    # Single USD value with "from/trên" prefix
    usd_single = re.search(r'\$\s*([\d,]+(?:\.\d+)?)', text)
    if usd_single:
        val = float(usd_single.group(1).replace(",", ""))
        if re.search(r'(trên|from|trở\s*lên|tối\s*thiểu|từ)', text, re.IGNORECASE):
            result.min_vnd = int(val * USD_TO_VND)
        elif re.search(r'(dưới|under|tối\s*đa|đến)', text, re.IGNORECASE):
            result.max_vnd = int(val * USD_TO_VND)
        else:
            result.min_vnd = int(val * USD_TO_VND)
            result.max_vnd = int(val * USD_TO_VND)
        result.currency = "USD"
        return result

    # USD range without $ symbol: "1000 - 2000 USD"
    usd_range = re.search(
        r'([\d,]+(?:\.\d+)?)\s*(?:-|–|đến|to)\s*([\d,]+(?:\.\d+)?)\s*(?:USD|usd)',
        text
    )
    if usd_range:
        min_usd = float(usd_range.group(1).replace(",", ""))
        max_usd = float(usd_range.group(2).replace(",", ""))
        result.min_vnd = int(min_usd * USD_TO_VND)
        result.max_vnd = int(max_usd * USD_TO_VND)
        result.currency = "USD"
        return result

    # Vietnamese "triệu" (million VND) patterns
    # "10 - 15 triệu" or "10-15 trieu"
    trieu_range = re.search(
        r'([\d,.]+)\s*(?:-|–|đến|to)\s*([\d,.]+)\s*(?:triệu|trieu|tr)',
        text, re.IGNORECASE
    )
    if trieu_range:
        result.min_vnd = int(float(trieu_range.group(1).replace(",", ".")) * 1_000_000)
        result.max_vnd = int(float(trieu_range.group(2).replace(",", ".")) * 1_000_000)
        return result

    # "18tr-25tr" shorthand
    tr_range = re.search(
        r'([\d,.]+)\s*tr\s*(?:-|–)\s*([\d,.]+)\s*tr',
        text, re.IGNORECASE
    )
    if tr_range:
        result.min_vnd = int(float(tr_range.group(1).replace(",", ".")) * 1_000_000)
        result.max_vnd = int(float(tr_range.group(2).replace(",", ".")) * 1_000_000)
        return result

    # "Trên 20 triệu" or "Từ 10tr"
    above_match = re.search(
        r'(?:trên|từ|from|tối\s*thiểu)\s*([\d,.]+)\s*(?:triệu|trieu|tr)',
        text, re.IGNORECASE
    )
    if above_match:
        result.min_vnd = int(float(above_match.group(1).replace(",", ".")) * 1_000_000)
        return result

    # "Dưới 10 triệu" or "Đến 15tr"
    below_match = re.search(
        r'(?:dưới|đến|under|tối\s*đa|up\s*to)\s*([\d,.]+)\s*(?:triệu|trieu|tr)',
        text, re.IGNORECASE
    )
    if below_match:
        result.max_vnd = int(float(below_match.group(1).replace(",", ".")) * 1_000_000)
        return result

    # Bare "triệu" number: "15 triệu"
    bare_trieu = re.search(r'([\d,.]+)\s*(?:triệu|trieu|tr)', text, re.IGNORECASE)
    if bare_trieu:
        val = int(float(bare_trieu.group(1).replace(",", ".")) * 1_000_000)
        result.min_vnd = val
        result.max_vnd = val
        return result

    # Full VND amounts: "10,000,000 - 15,000,000"
    vnd_range = re.search(
        r'([\d,]+)\s*(?:-|–|đến|to)\s*([\d,]+)\s*(?:₫|VND|đồng|đ)?',
        text, re.IGNORECASE
    )
    if vnd_range:
        min_val = int(vnd_range.group(1).replace(",", ""))
        max_val = int(vnd_range.group(2).replace(",", ""))
        if min_val > 100_000:  # likely VND, not some other number
            result.min_vnd = min_val
            result.max_vnd = max_val
            return result

    return result
