import re
from urllib.parse import quote

from models import Job
from .base import APICrawler


class LinkedInCrawler(APICrawler):
    """Crawls LinkedIn's public guest jobs API.

    Uses the guest API endpoint which returns HTML fragments.
    Less aggressively rate-limited than the full page, but still
    requires respectful delays and ideally proxy rotation.
    """

    PLATFORM_NAME = "linkedin"
    BASE_URL = "https://www.linkedin.com"
    GUEST_API = "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"

    async def crawl(self) -> list[Job]:
        jobs: list[Job] = []
        keyword = self.config.keyword or ""

        for page_num in range(self.config.max_pages):
            start = page_num * 25
            params = f"location=Vietnam&geoId=104195383&start={start}"
            if keyword:
                params = f"keywords={quote(keyword)}&{params}"
            url = f"{self.GUEST_API}?{params}"

            self.log.info(f"Fetching offset {start}: {url}")

            try:
                html = await self.api_get(url)
            except Exception as e:
                self.log.error(f"API error at offset {start}: {e}")
                break

            if not html or len(html.strip()) < 100:
                self.log.info(f"No more jobs at offset {start}")
                break

            # Parse HTML fragments for job cards
            # LinkedIn guest API returns <li> elements with base-card classes
            page_jobs = self._parse_html(html)

            if not page_jobs:
                self.log.info(f"No jobs parsed from offset {start}")
                break

            jobs.extend(page_jobs)
            self.log.info(f"Offset {start}: {len(page_jobs)} jobs parsed")

            # LinkedIn needs longer delays
            await self.delay()
            await self.delay()

        self.log.info(f"Total jobs crawled: {len(jobs)}")
        return jobs

    def _parse_html(self, html: str) -> list[Job]:
        """Parse LinkedIn guest API HTML fragments into Job objects."""
        jobs = []

        # Split into individual cards
        cards = re.split(r'<li\b', html)

        for card in cards[1:]:  # skip first empty split
            try:
                # Title
                title_match = re.search(
                    r'base-search-card__title[^>]*>([^<]+)<', card
                )
                if not title_match:
                    title_match = re.search(r'<h3[^>]*>([^<]+)<', card)
                title = title_match.group(1).strip() if title_match else ""

                # Company (nested inside subtitle > a.hidden-nested-link)
                company_match = re.search(
                    r'hidden-nested-link[^>]*>\s*([^<]+?)\s*<', card
                )
                if not company_match:
                    company_match = re.search(
                        r'base-search-card__subtitle[^>]*>\s*(?:<[^>]*>)?\s*([^<]+)<', card
                    )
                company = company_match.group(1).strip() if company_match else ""

                # Location
                location_match = re.search(
                    r'job-search-card__location[^>]*>([^<]+)<', card
                )
                location = location_match.group(1).strip() if location_match else ""

                # URL
                url_match = re.search(
                    r'href="(https://[^"]*linkedin\.com/jobs/view/[^"?]*)', card
                )
                if not url_match:
                    url_match = re.search(
                        r'href="(https://[^"]*linkedin\.com/jobs/[^"?]*)', card
                    )
                href = url_match.group(1) if url_match else ""

                # Posted date
                posted_match = re.search(
                    r'<time[^>]*datetime="([^"]*)"', card
                )
                posted = posted_match.group(1) if posted_match else ""

                if title and href:
                    jobs.append(Job(
                        title=title,
                        company=company,
                        location=location or "Vietnam",
                        platform=self.PLATFORM_NAME,
                        url=href,
                        posted_date=posted,
                    ))
            except Exception as e:
                self.log.debug(f"Error parsing LinkedIn card: {e}")
                continue

        return jobs
