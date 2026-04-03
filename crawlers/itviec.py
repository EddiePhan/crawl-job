from models import Job
from .base import BrowserCrawler


class ITviecCrawler(BrowserCrawler):
    """Crawls ITviec.com IT job listings.

    Uses server-rendered HTML with .job-card divs. Data attributes
    contain job slugs. ~54 pages × 20 jobs = ~1,076 IT jobs.
    """

    PLATFORM_NAME = "itviec"
    BASE_URL = "https://itviec.com"

    async def crawl(self) -> list[Job]:
        jobs: list[Job] = []
        keyword = self.config.keyword or ""

        for page_num in range(1, self.config.max_pages + 1):
            if keyword:
                url = f"{self.BASE_URL}/it-jobs/{keyword}?page={page_num}"
            else:
                url = f"{self.BASE_URL}/it-jobs?page={page_num}"

            self.log.info(f"Crawling page {page_num}: {url}")
            try:
                await self.safe_goto(url)
            except Exception as e:
                self.log.error(f"Failed to load page {page_num}: {e}")
                break

            await self.page.wait_for_timeout(2000)

            cards = self.page.locator("div.job-card")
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
                    h3 = card.locator("h3[data-search--job-selection-target='jobTitle']").first
                    if await h3.count() > 0:
                        title = (await h3.inner_text()).strip()
                    else:
                        h3 = card.locator("h3").first
                        if await h3.count() > 0:
                            title = (await h3.inner_text()).strip()

                    # Company: prefer visible text link over tooltip
                    company = ""
                    # First try the company name text link
                    comp_text = card.locator("a.text-rich-grey[href*='/companies/']").first
                    if await comp_text.count() > 0:
                        company = (await comp_text.inner_text()).strip()

                    # Fallback to logo link tooltip
                    if not company:
                        comp_link = card.locator("a.logo-employer-card[href*='/companies/']").first
                        if await comp_link.count() > 0:
                            company = (await comp_link.get_attribute("data-bs-original-title")) or ""
                            if not company:
                                company = (await comp_link.get_attribute("title")) or ""

                    # Salary (often behind login wall)
                    salary = ""
                    sal_el = card.locator(".salary").first
                    if await sal_el.count() > 0:
                        salary = (await sal_el.inner_text()).strip()
                        if "Sign in" in salary:
                            salary = ""

                    # Location
                    location = ""
                    # ITviec shows location in text-rich-grey divs after map icon
                    loc_els = card.locator("[class*='text-rich-grey']")
                    loc_count = await loc_els.count()
                    for li in range(loc_count):
                        try:
                            text = (await loc_els.nth(li).inner_text()).strip()
                            # Check if it looks like a location
                            if text and any(city in text for city in [
                                "Ho Chi Minh", "Ha Noi", "Da Nang",
                                "Hồ Chí Minh", "Hà Nội", "Đà Nẵng",
                                "Bình Dương", "Hải Phòng", "Cần Thơ",
                                "Remote", "All Cities",
                            ]):
                                location = text
                                break
                        except Exception:
                            continue

                    # Skill tags
                    tags = []
                    tag_els = card.locator("a.itag")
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
                    time_el = card.locator("span.small-text.text-dark-grey").first
                    if await time_el.count() > 0:
                        posted = (await time_el.inner_text()).strip()

                    # URL from data attribute
                    href = ""
                    job_slug = await card.get_attribute("data-search--job-selection-job-slug-value")
                    if job_slug:
                        href = f"{self.BASE_URL}/it-jobs/{job_slug}"
                    else:
                        link_el = card.locator("a[href*='/it-jobs/']").first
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
                            tags=tags,
                            posted_date=posted,
                        ))
                except Exception as e:
                    self.log.warning(f"Error parsing card {i}: {e}")
                    continue

            await self.delay()

        self.log.info(f"Total jobs crawled: {len(jobs)}")
        return jobs
