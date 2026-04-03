from models import Job
from .base import APICrawler


class VietnamWorksCrawler(APICrawler):
    """Crawls VietnamWorks using their public search API.

    Uses POST ms.vietnamworks.com/job-search/v1.0/search which returns
    structured JSON with all job data. ~13,000+ active jobs, 50 per page.
    """

    PLATFORM_NAME = "vietnamworks"
    BASE_URL = "https://www.vietnamworks.com"
    API_URL = "https://ms.vietnamworks.com/job-search/v1.0/search"

    async def crawl(self) -> list[Job]:
        jobs: list[Job] = []
        keyword = self.config.keyword or ""

        for page_num in range(self.config.max_pages):
            payload = {
                "userId": 0,
                "query": keyword,
                "filter": [],
                "ranges": [],
                "order": [],
                "hitsPerPage": 50,
                "page": page_num,
                "retrieveFields": [
                    "jobTitle", "jobId", "jobUrl", "companyName",
                    "salary", "prettySalary", "workingLocations",
                    "salaryMin", "salaryMax", "isSalaryVisible",
                    "alias", "skills", "companyLogo", "companyId",
                    "approvedOn", "expiredOn", "benefits",
                    "jobLevel", "jobLevelVI", "industriesV3",
                    "jobDescription", "jobRequirement",
                ],
            }

            self.log.info(f"Fetching page {page_num + 1} via API")

            try:
                data = await self.api_post(self.API_URL, json=payload)
            except Exception as e:
                self.log.error(f"API error on page {page_num + 1}: {e}")
                break

            meta = data.get("meta", {})
            hits = data.get("data", [])
            total_pages = meta.get("nbPages", 0)
            total_hits = meta.get("nbHits", 0)

            if page_num == 0:
                self.log.info(f"Total jobs available: {total_hits} ({total_pages} pages)")

            if not hits:
                self.log.info(f"No more jobs at page {page_num + 1}")
                break

            for hit in hits:
                # Location
                locations = hit.get("workingLocations", [])
                location_str = ", ".join(
                    loc.get("cityNameVI") or loc.get("cityName", "")
                    for loc in locations
                    if loc.get("cityNameVI") or loc.get("cityName")
                )

                # Skills/tags
                skills = hit.get("skills", [])
                tags = []
                for s in skills:
                    if isinstance(s, dict):
                        tags.append(s.get("skillName", ""))
                    elif isinstance(s, str):
                        tags.append(s)

                # URL
                alias = hit.get("alias", "")
                job_id = hit.get("jobId", "")
                url = f"{self.BASE_URL}/{alias}-{job_id}-jv" if alias else hit.get("jobUrl", "")

                # Salary
                salary = hit.get("prettySalary", "")
                if not salary and hit.get("isSalaryVisible"):
                    salary_min = hit.get("salaryMin", 0)
                    salary_max = hit.get("salaryMax", 0)
                    if salary_min and salary_max:
                        salary = f"{salary_min}-{salary_max}"

                # Description (from API — no extra request needed)
                description = hit.get("jobDescription", "")
                requirements = hit.get("jobRequirement", "")
                full_desc = description
                if requirements:
                    full_desc = f"{description}\n\n--- Requirements ---\n{requirements}" if description else requirements

                # Benefits
                benefits_list = hit.get("benefits", [])
                benefits_str = ""
                if isinstance(benefits_list, list):
                    benefit_names = []
                    for b in benefits_list:
                        if isinstance(b, dict):
                            benefit_names.append(b.get("benefitName", ""))
                        elif isinstance(b, str):
                            benefit_names.append(b)
                    benefits_str = ", ".join(n for n in benefit_names if n)

                jobs.append(Job(
                    title=hit.get("jobTitle", ""),
                    company=hit.get("companyName", ""),
                    location=location_str or "Vietnam",
                    platform=self.PLATFORM_NAME,
                    url=url,
                    salary=salary,
                    description=full_desc,
                    tags=[t for t in tags if t],
                    posted_date=hit.get("approvedOn", ""),
                    job_type=hit.get("jobLevelVI") or hit.get("jobLevel", ""),
                    benefits=benefits_str,
                ))

            self.log.info(f"Page {page_num + 1}: {len(hits)} jobs fetched")

            if page_num + 1 >= total_pages:
                break

            await self.delay()

        self.log.info(f"Total jobs crawled: {len(jobs)}")
        return jobs
