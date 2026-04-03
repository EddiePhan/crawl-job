from .base import BaseCrawler, BrowserCrawler, APICrawler
from .vietnamworks import VietnamWorksCrawler
from .topcv import TopCVCrawler
from .itviec import ITviecCrawler
from .careerbuilder import CareerBuilderCrawler
from .linkedin import LinkedInCrawler
from .glassdoor import GlassdoorCrawler
from .upwork import UpworkCrawler

# Default crawlers (reliable, tested)
CRAWLERS: dict[str, type[BaseCrawler]] = {
    "vietnamworks": VietnamWorksCrawler,
    "topcv": TopCVCrawler,
    "itviec": ITviecCrawler,
    "careerbuilder": CareerBuilderCrawler,
    "linkedin": LinkedInCrawler,
}

# Experimental crawlers (may be blocked or unreliable)
EXPERIMENTAL_CRAWLERS: dict[str, type[BaseCrawler]] = {
    "glassdoor": GlassdoorCrawler,
    "upwork": UpworkCrawler,
}

# Combined for --list-platforms
ALL_CRAWLERS = {**CRAWLERS, **EXPERIMENTAL_CRAWLERS}

__all__ = ["CRAWLERS", "EXPERIMENTAL_CRAWLERS", "ALL_CRAWLERS", "BaseCrawler"]
