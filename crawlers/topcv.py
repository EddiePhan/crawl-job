from models import Job
from .base import BrowserCrawler


class TopCVCrawler(BrowserCrawler):
    """Crawls TopCV using the server-rendered search page.

    Uses /tim-viec-lam-moi-nhat?page=N which has div.job-item-search-result
    cards with structured HTML. Up to 200 pages available.
    """

    PLATFORM_NAME = "topcv"
    BASE_URL = "https://www.topcv.vn"

    async def crawl(self) -> list[Job]:
        jobs: list[Job] = []
        keyword = self.config.keyword or ""

        for page_num in range(1, self.config.max_pages + 1):
            if keyword:
                url = f"{self.BASE_URL}/tim-viec-lam-moi-nhat?keyword={keyword}&page={page_num}"
            else:
                url = f"{self.BASE_URL}/tim-viec-lam-moi-nhat?page={page_num}"

            self.log.info(f"Crawling page {page_num}: {url}")
            try:
                await self.safe_goto(url)
            except Exception as e:
                self.log.error(f"Failed to load page {page_num}: {e}")
                break

            await self.page.wait_for_timeout(2000)

            # Server-rendered page uses .job-item-search-result
            cards = self.page.locator("div.job-item-search-result")
            count = await cards.count()

            if count == 0:
                # Fallback to featured job items (Vue SPA page)
                cards = self.page.locator(".feature-job-item")
                count = await cards.count()

            if count == 0:
                self.log.info(f"No more jobs on page {page_num}")
                break

            self.log.info(f"Found {count} jobs on page {page_num}")

            for i in range(count):
                card = cards.nth(i)
                try:
                    job_id = await card.get_attribute("data-job-id") or ""

                    # Title
                    title = ""
                    for ts in ["h3.title a span", "h3.title a", "strong.job_title", "h3 a"]:
                        el = card.locator(ts).first
                        if await el.count() > 0:
                            title = (await el.inner_text()).strip()
                            if title:
                                break

                    # Company
                    company = ""
                    for cs in ["span.company-name", "a.company", "a.company_name"]:
                        el = card.locator(cs).first
                        if await el.count() > 0:
                            company = (await el.inner_text()).strip()
                            if company:
                                break

                    # Salary
                    salary = ""
                    for ss in ["label.title-salary", "label.salary span", "div.salary span", ".salary"]:
                        el = card.locator(ss).first
                        if await el.count() > 0:
                            salary = (await el.inner_text()).strip()
                            if salary:
                                break

                    # Location
                    location = ""
                    for ls in ["label.address span.city-text", "div.address span", ".address span"]:
                        el = card.locator(ls).first
                        if await el.count() > 0:
                            location = (await el.inner_text()).strip()
                            if location:
                                break

                    # Experience
                    experience = ""
                    exp_el = card.locator("label.exp span").first
                    if await exp_el.count() > 0:
                        experience = (await exp_el.inner_text()).strip()

                    # Tags
                    tags = []
                    tag_els = card.locator("div.tag a.item-tag, a.item-tag")
                    tag_count = await tag_els.count()
                    for t in range(min(tag_count, 10)):
                        try:
                            tag = (await tag_els.nth(t).inner_text()).strip()
                            if tag:
                                tags.append(tag)
                        except Exception:
                            continue

                    # Posted time
                    posted = ""
                    posted_el = card.locator("label.label-update").first
                    if await posted_el.count() > 0:
                        posted = (await posted_el.inner_text()).strip()

                    # URL
                    href = ""
                    link_el = card.locator("h3.title a[href], h3 a[href], a.title[href]").first
                    if await link_el.count() > 0:
                        href = await link_el.get_attribute("href") or ""
                    elif job_id:
                        href = f"{self.BASE_URL}/viec-lam/job/{job_id}.html"
                    else:
                        link_el = card.locator("a[href*='/viec-lam/']").first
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
                            experience=experience,
                            tags=tags,
                            posted_date=posted,
                        ))
                except Exception as e:
                    self.log.warning(f"Error parsing card {i}: {e}")
                    continue

            await self.delay()

        self.log.info(f"Total jobs crawled: {len(jobs)}")
        return jobs
