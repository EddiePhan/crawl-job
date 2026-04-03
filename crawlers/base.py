import asyncio
import random
from abc import ABC, abstractmethod

import aiohttp
from playwright.async_api import async_playwright, Browser, Page, BrowserContext

from config import CrawlConfig
from logger import get_logger
from models import Job
from utils.retry import async_retry


class BaseCrawler(ABC):
    """Minimal base class for all job crawlers."""

    PLATFORM_NAME: str = ""
    BASE_URL: str = ""

    def __init__(self, config: CrawlConfig):
        self.config = config
        self.jobs: list[Job] = []
        self.log = get_logger(f"crawler.{self.PLATFORM_NAME}")

    async def delay(self):
        """Random delay between requests to be respectful."""
        wait = random.uniform(self.config.min_delay, self.config.max_delay)
        await asyncio.sleep(wait)

    @abstractmethod
    async def crawl(self) -> list[Job]:
        """Crawl the platform and return list of jobs."""
        ...

    @abstractmethod
    async def run(self) -> list[Job]:
        """Full lifecycle: setup, crawl, teardown."""
        ...


class BrowserCrawler(BaseCrawler):
    """Base class for crawlers that use Playwright browser automation."""

    def __init__(self, config: CrawlConfig):
        super().__init__(config)
        self.browser: Browser | None = None
        self.context: BrowserContext | None = None
        self.page: Page | None = None
        self._pw = None

    async def start(self, browser: Browser | None = None):
        """Launch browser and set up context.

        Args:
            browser: Optional shared browser instance. If provided, only
                     creates a new context instead of launching a new browser.
        """
        if browser:
            self.browser = browser
            self._shared_browser = True
        else:
            self._pw = await async_playwright().start()
            proxy = None
            if self.config.proxy_list:
                proxy_url = random.choice(self.config.proxy_list)
                proxy = {"server": proxy_url}
            self.browser = await self._pw.chromium.launch(
                headless=self.config.headless,
                slow_mo=self.config.slow_mo,
                proxy=proxy,
            )
            self._shared_browser = False

        self.context = await self.browser.new_context(
            viewport={"width": 1920, "height": 1080},
            user_agent=(
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            ),
        )
        self.page = await self.context.new_page()

    async def stop(self):
        """Clean up browser resources."""
        if self.context:
            await self.context.close()
        if not self._shared_browser:
            if self.browser:
                await self.browser.close()
            if self._pw:
                await self._pw.stop()

    @async_retry(max_retries=3, base_delay=2.0, exceptions=(Exception,))
    async def safe_goto(self, url: str, timeout: int = 30000) -> bool:
        """Navigate to URL with retry and error handling."""
        await self.page.goto(url, wait_until="domcontentloaded", timeout=timeout)
        return True

    async def safe_text(self, selector: str, default: str = "") -> str:
        """Extract text from a selector, returning default on failure."""
        try:
            el = self.page.locator(selector).first
            if await el.count() > 0:
                return (await el.inner_text()).strip()
        except Exception as e:
            self.log.debug(f"safe_text({selector}) failed: {e}")
        return default

    async def safe_attr(self, selector: str, attr: str, default: str = "") -> str:
        """Extract attribute from a selector, returning default on failure."""
        try:
            el = self.page.locator(selector).first
            if await el.count() > 0:
                return (await el.get_attribute(attr)) or default
        except Exception as e:
            self.log.debug(f"safe_attr({selector}, {attr}) failed: {e}")
        return default

    async def run(self) -> list[Job]:
        """Full lifecycle: start browser, crawl, stop browser."""
        try:
            await self.start()
            self.jobs = await self.crawl()
            return self.jobs
        finally:
            await self.stop()


class APICrawler(BaseCrawler):
    """Base class for crawlers that use HTTP APIs (no browser needed)."""

    def __init__(self, config: CrawlConfig):
        super().__init__(config)
        self.session: aiohttp.ClientSession | None = None

    async def start(self):
        """Create an aiohttp session with connection pooling."""
        connector = aiohttp.TCPConnector(limit=10)
        self.session = aiohttp.ClientSession(
            connector=connector,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
                ),
            },
        )

    async def stop(self):
        """Close the HTTP session."""
        if self.session:
            await self.session.close()

    @async_retry(max_retries=3, base_delay=2.0, exceptions=(aiohttp.ClientError, asyncio.TimeoutError))
    async def api_post(self, url: str, json: dict, timeout: int = 30) -> dict:
        """Make a POST request with retry logic."""
        async with self.session.post(
            url, json=json, timeout=aiohttp.ClientTimeout(total=timeout)
        ) as resp:
            resp.raise_for_status()
            return await resp.json()

    @async_retry(max_retries=3, base_delay=2.0, exceptions=(aiohttp.ClientError, asyncio.TimeoutError))
    async def api_get(self, url: str, timeout: int = 30) -> str:
        """Make a GET request with retry logic. Returns text content."""
        async with self.session.get(
            url, timeout=aiohttp.ClientTimeout(total=timeout)
        ) as resp:
            resp.raise_for_status()
            return await resp.text()

    async def run(self) -> list[Job]:
        """Full lifecycle: start session, crawl, stop session."""
        try:
            await self.start()
            self.jobs = await self.crawl()
            return self.jobs
        finally:
            await self.stop()
