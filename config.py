from dataclasses import dataclass, field


@dataclass
class CrawlConfig:
    """Configuration for the job crawler."""
    # Browser settings
    headless: bool = True
    slow_mo: int = 0

    # Rate limiting
    min_delay: float = 1.0
    max_delay: float = 3.0

    # Pagination
    max_pages: int = 50

    # Storage
    db_path: str = "jobs.db"
    export_dir: str = "exports"

    # Platforms to crawl (empty = all)
    platforms: list[str] = field(default_factory=list)

    # Search filters
    keyword: str = ""
    location: str = "Vietnam"

    # Detail crawling
    with_details: bool = False
    max_details: int = 100  # max detail pages to fetch per platform

    # Proxy
    proxy_list: list[str] = field(default_factory=list)
    proxy_rotation: str = "random"  # "random" or "round-robin"

    # Logging
    verbose: bool = False
    debug: bool = False
