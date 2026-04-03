import os
from urllib.parse import quote

from playwright.async_api import async_playwright
from playwright_stealth import Stealth

from models import Job
from .base import BrowserCrawler


class UpworkCrawler(BrowserCrawler):
    """Crawls Upwork freelance job listings via browser automation.

    Requires Upwork account login (persistent browser profile at
    ~/.crawl-job/upwork-profile/). First run must use --no-headless
    to log in manually. Session persists for subsequent headless runs.

    Uses /nx/find-work/ authenticated endpoint with search input.
    """

    PLATFORM_NAME = "upwork"
    BASE_URL = "https://www.upwork.com"
    PROFILE_DIR = os.path.expanduser("~/.crawl-job/upwork-profile")

    async def start(self, browser=None):
        """Launch browser with persistent profile and stealth patches."""
        os.makedirs(self.PROFILE_DIR, exist_ok=True)

        if browser:
            await super().start(browser)
        else:
            self._pw = await async_playwright().start()
            proxy = None
            if self.config.proxy_list:
                import random
                proxy_url = random.choice(self.config.proxy_list)
                proxy = {"server": proxy_url}

            self.context = await self._pw.chromium.launch_persistent_context(
                user_data_dir=self.PROFILE_DIR,
                headless=self.config.headless,
                slow_mo=self.config.slow_mo,
                viewport={"width": 1920, "height": 1080},
                user_agent=(
                    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
                ),
                proxy=proxy,
            )
            self.browser = None
            self._shared_browser = False
            self.page = (
                self.context.pages[0]
                if self.context.pages
                else await self.context.new_page()
            )

        stealth = Stealth()
        await stealth.apply_stealth_async(self.page)

    async def stop(self):
        """Close persistent context (profile stays on disk)."""
        if self.context:
            await self.context.close()
        if self._pw:
            await self._pw.stop()

    async def _wait_for_cloudflare(self) -> bool:
        """Poll until Cloudflare challenge resolves. Returns True if passed."""
        title = await self.page.title()
        if "just a moment" not in title.lower():
            return True

        self.log.warning("Cloudflare challenge detected.")
        if self.config.headless:
            self.log.error(
                "Cannot solve in headless mode. "
                "Run with --no-headless first."
            )
            return False

        self.log.info("Waiting for Cloudflare to resolve (up to 90s)...")
        for _ in range(30):
            await self.page.wait_for_timeout(3000)
            if "just a moment" not in (await self.page.title()).lower():
                self.log.info("Cloudflare passed!")
                await self.page.wait_for_timeout(2000)
                return True
        return False

    async def _ensure_logged_in(self) -> bool:
        """Navigate to find-work and ensure user is authenticated."""
        await self.safe_goto(f"{self.BASE_URL}/nx/find-work/", timeout=30000)
        await self.page.wait_for_timeout(3000)

        if not await self._wait_for_cloudflare():
            return False

        if "/login" not in self.page.url and "account-security" not in self.page.url:
            return True

        if self.config.headless:
            self.log.error(
                "Login required. Run with --no-headless to log in. "
                "Session persists for future headless runs."
            )
            return False

        self.log.info(">>> Log in to Upwork in the browser. Waiting up to 120s...")
        for _ in range(40):
            await self.page.wait_for_timeout(3000)
            if "/login" not in self.page.url and "account-security" not in self.page.url:
                self.log.info("Login successful!")
                await self.page.wait_for_timeout(3000)
                return True

        self.log.error("Login timeout.")
        return False

    async def crawl(self) -> list[Job]:
        jobs: list[Job] = []
        keyword = self.config.keyword or "python"
        seen_urls: set[str] = set()

        if not await self._ensure_logged_in():
            return jobs

        # After login we land on /nx/find-work/best-matches
        # Best Matches has more jobs than Most Recent, so use it as default
        await self.page.wait_for_timeout(3000)
        self.log.info("Collecting jobs from Best Matches feed...")

        # Upwork uses infinite scroll — scroll and collect
        for page_num in range(1, self.config.max_pages + 1):
            self.log.info(f"Collecting jobs (scroll batch {page_num})...")

            # Wait for job list to render
            try:
                await self.page.wait_for_selector(
                    "[data-test='job-tile-list']",
                    timeout=15000,
                )
            except Exception:
                self.log.warning("Job list not found")
                if not await self._wait_for_cloudflare():
                    break
                continue

            await self.page.wait_for_timeout(2000)
            page_jobs = await self._parse_job_tiles(seen_urls)

            if page_jobs:
                jobs.extend(page_jobs)
                self.log.info(f"Batch {page_num}: {len(page_jobs)} new jobs (total: {len(jobs)})")
            else:
                self.log.info(f"No new jobs in batch {page_num}")
                if page_num > 1:
                    break

            if page_num < self.config.max_pages:
                # Scroll down to trigger loading more jobs
                await self.page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                await self.delay()
                await self.delay()
                await self.page.wait_for_timeout(3000)

        self.log.info(f"Total jobs crawled: {len(jobs)}")
        return jobs

    async def _parse_job_tiles(self, seen_urls: set[str]) -> list[Job]:
        """Parse job tiles from the current page state."""
        jobs: list[Job] = []

        # Job tiles are inside [data-test='job-tile-list']
        # Each tile contains a title link, description, budget, skills, etc.
        # Find all links that look like job title links
        container = self.page.locator("[data-test='job-tile-list']")
        if await container.count() == 0:
            return jobs

        # Each job "section" in the feed has a title with a link
        # Use the "Job feedback" pattern: title appears right after
        # "Job feedback {title}" accessibility text
        # Job detail links match pattern: /jobs/{slug}~{id}/
        title_links = container.locator("a[href*='/jobs/'][href*='~']")
        count = await title_links.count()

        self.log.info(f"Found {count} potential job links")

        # Parse each job by finding parent tile context
        processed_titles = set()
        for i in range(count):
            try:
                link = title_links.nth(i)
                title = (await link.inner_text()).strip()

                # Skip duplicates and non-job links
                if not title or title in processed_titles or len(title) < 5:
                    continue

                href = await link.get_attribute("href") or ""
                if not href or "/jobs/" not in href or "~" not in href:
                    continue

                url = href if href.startswith("http") else f"{self.BASE_URL}{href}"
                url = url.split("?")[0]

                if url in seen_urls:
                    continue

                processed_titles.add(title)
                seen_urls.add(url)

                # Find the closest parent tile/section for context
                # Walk up to find the tile boundary
                tile = link.locator("xpath=ancestor::section[1] | ancestor::article[1] | ancestor::div[contains(@class,'up-card')]")
                if await tile.count() == 0:
                    # Fallback: use a large parent div
                    tile = link.locator("xpath=ancestor::div[position()=5]")

                job = await self._extract_job_data(tile, title, url)
                jobs.append(job)

            except Exception as e:
                self.log.debug(f"Error parsing job link {i}: {e}")
                continue

        return jobs

    async def _extract_job_data(self, tile, title: str, url: str) -> Job:
        """Extract structured data from a job tile element."""
        # Description
        description = ""
        desc_el = tile.locator("[data-test='job-description-text']").first
        if await desc_el.count() > 0:
            description = (await desc_el.inner_text()).strip()

        # Budget
        salary = ""
        budget_el = tile.locator("[data-test='budget']").first
        if await budget_el.count() > 0:
            salary = (await budget_el.inner_text()).strip()
        if not salary:
            # Look for any $ amount in the tile
            type_el = tile.locator("[data-test='job-type']").first
            if await type_el.count() > 0:
                salary = (await type_el.inner_text()).strip()

        # Skills/tags
        tags = []
        tag_els = tile.locator("[data-test='attr-item']")
        tag_count = await tag_els.count()
        for t in range(min(tag_count, 15)):
            try:
                tag = (await tag_els.nth(t).inner_text()).strip()
                if tag and len(tag) < 50:
                    tags.append(tag)
            except Exception:
                continue

        # Experience level
        experience = ""
        exp_el = tile.locator("[data-test='contractor-tier']").first
        if await exp_el.count() > 0:
            experience = (await exp_el.inner_text()).strip()

        # Client country
        location = "Remote"
        loc_el = tile.locator("[data-test='client-country']").first
        if await loc_el.count() > 0:
            client_loc = (await loc_el.inner_text()).strip()
            if client_loc:
                location = f"Remote (Client: {client_loc})"

        # Posted time
        posted = ""
        time_el = tile.locator("small:has-text('ago'), span:has-text('ago')").first
        if await time_el.count() > 0:
            posted = (await time_el.inner_text()).strip()

        # Job type
        job_type = ""
        jt_el = tile.locator("[data-test='job-type']").first
        if await jt_el.count() > 0:
            job_type = (await jt_el.inner_text()).strip()

        return Job(
            title=title,
            company="Upwork Client",
            location=location,
            platform=self.PLATFORM_NAME,
            url=url,
            salary=salary,
            description=description,
            tags=tags,
            posted_date=posted,
            job_type=job_type,
            experience=experience,
        )
