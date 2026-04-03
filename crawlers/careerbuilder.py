from models import Job
from .base import BrowserCrawler


class CareerBuilderCrawler(BrowserCrawler):
    """Crawls CareerViet.vn (formerly CareerBuilder.vn).

    careerbuilder.vn redirects to careerviet.vn. Uses server-rendered HTML
    with div.job-item cards. Pagination is URL-based: trang-{N} in the slug.
    ~495 pages × 50 jobs = ~24,750 total jobs.
    """

    PLATFORM_NAME = "careerbuilder"
    BASE_URL = "https://careerviet.vn"

    async def crawl(self) -> list[Job]:
        jobs: list[Job] = []
        keyword = self.config.keyword or ""

        for page_num in range(1, self.config.max_pages + 1):
            # CareerViet uses URL-slug pagination, NOT query params
            if keyword:
                if page_num == 1:
                    url = f"{self.BASE_URL}/viec-lam/{keyword}-k-vi.html"
                else:
                    url = f"{self.BASE_URL}/viec-lam/{keyword}-trang-{page_num}-k-vi.html"
            else:
                if page_num == 1:
                    url = f"{self.BASE_URL}/viec-lam/tat-ca-viec-lam-vi.html"
                else:
                    url = f"{self.BASE_URL}/viec-lam/tat-ca-viec-lam-trang-{page_num}-vi.html"

            self.log.info(f"Crawling page {page_num}: {url}")
            try:
                await self.safe_goto(url)
            except Exception as e:
                self.log.error(f"Failed to load page {page_num}: {e}")
                break

            await self.page.wait_for_timeout(2000)

            cards = self.page.locator("div.job-item")
            count = await cards.count()

            if count == 0:
                self.log.info(f"No more jobs on page {page_num}")
                break

            self.log.info(f"Found {count} jobs on page {page_num}")

            for i in range(count):
                card = cards.nth(i)
                try:
                    # Title
                    title = ""
                    title_el = card.locator(".title h2 a.job_link").first
                    if await title_el.count() > 0:
                        title = (await title_el.get_attribute("title")) or ""
                        if not title:
                            title = (await title_el.inner_text()).strip()

                    # Company
                    company = ""
                    comp_el = card.locator("a.company-name").first
                    if await comp_el.count() > 0:
                        company = (await comp_el.inner_text()).strip()

                    # Salary
                    salary = ""
                    sal_el = card.locator(".salary p").first
                    if await sal_el.count() > 0:
                        salary = (await sal_el.inner_text()).strip()

                    # Location
                    location = ""
                    loc_els = card.locator(".location li")
                    loc_count = await loc_els.count()
                    locs = []
                    for li in range(min(loc_count, 5)):
                        try:
                            loc = (await loc_els.nth(li).inner_text()).strip()
                            if loc:
                                locs.append(loc)
                        except Exception:
                            continue
                    location = ", ".join(locs)

                    # Posted/updated date
                    posted = ""
                    time_els = card.locator(".time li time")
                    if await time_els.count() > 1:
                        posted = (await time_els.nth(1).inner_text()).strip()
                    elif await time_els.count() > 0:
                        posted = (await time_els.first.inner_text()).strip()

                    # Benefits/welfare tags
                    tags = []
                    welfare_els = card.locator(".welfare li")
                    welfare_count = await welfare_els.count()
                    for w in range(min(welfare_count, 5)):
                        try:
                            benefit = (await welfare_els.nth(w).inner_text()).strip()
                            if benefit:
                                tags.append(benefit)
                        except Exception:
                            continue

                    # URL
                    href = ""
                    if await title_el.count() > 0:
                        href = await title_el.get_attribute("href") or ""
                    if not href:
                        link_el = card.locator("a.job_link[href]").first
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
                            posted_date=posted,
                            tags=tags,
                        ))
                except Exception as e:
                    self.log.warning(f"Error parsing card {i}: {e}")
                    continue

            await self.delay()

        self.log.info(f"Total jobs crawled: {len(jobs)}")
        return jobs
