from urllib.parse import quote

from models import Job
from .base import BrowserCrawler


class GlassdoorCrawler(BrowserCrawler):
    """Crawls Glassdoor job listings for Vietnam.

    WARNING: Glassdoor has aggressive anti-bot measures. This crawler
    is experimental and may not work without proxy rotation.
    Consider using Glassdoor's official API for reliable access.
    """

    PLATFORM_NAME = "glassdoor"
    BASE_URL = "https://www.glassdoor.com"

    async def crawl(self) -> list[Job]:
        jobs: list[Job] = []
        keyword = self.config.keyword or ""

        for page_num in range(1, self.config.max_pages + 1):
            if keyword:
                url = (
                    f"{self.BASE_URL}/Job/vietnam-{quote(keyword)}-jobs"
                    f"-SRCH_IL.0,7_IN243_KO8,{8 + len(keyword)}"
                    f"_IP{page_num}.htm"
                )
            else:
                url = f"{self.BASE_URL}/Job/vietnam-jobs-SRCH_IL.0,7_IN243_IP{page_num}.htm"

            self.log.info(f"Crawling page {page_num}: {url}")
            try:
                await self.safe_goto(url, timeout=20000)
            except Exception as e:
                self.log.error(f"Failed to load page {page_num}: {e}")
                break

            await self.page.wait_for_timeout(3000)

            # Check for CAPTCHA/block
            blocked = self.page.locator("[class*='captcha'], [class*='challenge'], #px-captcha")
            if await blocked.count() > 0:
                self.log.warning("CAPTCHA detected, stopping crawl")
                break

            card_selectors = [
                "li.react-job-listing",
                "[data-test='jobListing']",
                ".job-listing",
                "[class*='JobCard']",
            ]

            cards = None
            for sel in card_selectors:
                locator = self.page.locator(sel)
                count = await locator.count()
                if count > 0:
                    cards = locator
                    self.log.info(f"Found {count} jobs with selector: {sel}")
                    break

            if not cards or await cards.count() == 0:
                self.log.info(f"No more jobs on page {page_num}")
                break

            for i in range(await cards.count()):
                card = cards.nth(i)
                try:
                    title = ""
                    for ts in [
                        "[data-test='job-title']", ".job-title",
                        "a[class*='jobTitle']", "h2 a", "h3 a",
                    ]:
                        el = card.locator(ts).first
                        if await el.count() > 0:
                            title = (await el.inner_text()).strip()
                            if title:
                                break

                    company = ""
                    for cs in [
                        "[data-test='emp-name']", ".employer-name",
                        "[class*='EmployerName']",
                    ]:
                        el = card.locator(cs).first
                        if await el.count() > 0:
                            company = (await el.inner_text()).strip()
                            if company:
                                break

                    location = ""
                    for ls in ["[data-test='emp-location']", ".location", "[class*='location']"]:
                        el = card.locator(ls).first
                        if await el.count() > 0:
                            location = (await el.inner_text()).strip()
                            if location:
                                break

                    salary = ""
                    for ss in ["[data-test='detailSalary']", ".salary-estimate", "[class*='salary']"]:
                        el = card.locator(ss).first
                        if await el.count() > 0:
                            salary = (await el.inner_text()).strip()
                            if salary:
                                break

                    href = ""
                    link_el = card.locator("a[href*='/job-listing/']").first
                    if await link_el.count() > 0:
                        href = await link_el.get_attribute("href") or ""
                    else:
                        link_el = card.locator("a[href]").first
                        if await link_el.count() > 0:
                            href = await link_el.get_attribute("href") or ""

                    if href and not href.startswith("http"):
                        href = self.BASE_URL + href

                    if title and href:
                        jobs.append(Job(
                            title=title,
                            company=company,
                            location=location or "Vietnam",
                            platform=self.PLATFORM_NAME,
                            url=href,
                            salary=salary,
                        ))
                except Exception as e:
                    self.log.warning(f"Error parsing card {i}: {e}")
                    continue

            await self.delay()
            await self.delay()

        self.log.info(f"Total jobs crawled: {len(jobs)}")
        return jobs
