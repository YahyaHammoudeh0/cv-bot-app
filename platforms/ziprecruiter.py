"""ZipRecruiter job platform adapter."""

import logging
from typing import List, Dict, Any, Optional
from .base_platform import BasePlatform, JobListing, ApplicationResult
from config.platforms import get_platform_config

logger = logging.getLogger(__name__)


class ZipRecruiterPlatform(BasePlatform):
    """ZipRecruiter job platform automation (more bot-tolerant)."""

    def __init__(self, browser_agent, config: Dict[str, Any]):
        super().__init__(browser_agent, config)
        self._platform_config = get_platform_config("ziprecruiter")

    @property
    def platform_name(self) -> str:
        return "ziprecruiter"

    @property
    def base_url(self) -> str:
        return "https://www.ziprecruiter.com"

    @property
    def jobs_url(self) -> str:
        return "https://www.ziprecruiter.com/jobs-search"

    async def search_jobs(
        self,
        query: str,
        location: str,
        filters: Optional[Dict[str, Any]] = None,
    ) -> List[JobListing]:
        """Search ZipRecruiter jobs with URL-based pagination and early stopping."""
        filters = filters or {}

        # Get pagination config - no more hardcoding!
        max_pages = filters.get("max_pages", self._platform_config.max_pages)

        # JavaScript to extract job listings from ZipRecruiter
        js_extract = """(function() {
    const jobs = [];
    const cards = document.querySelectorAll('.job_result, article[data-job-id], .job-listing');
    cards.forEach(card => {
        const titleEl = card.querySelector('.job_title, h2 a, [data-testid="job-title"]');
        const companyEl = card.querySelector('.job_org, .company-name, [data-testid="company-name"]');
        const locationEl = card.querySelector('.job_location, .location, [data-testid="location"]');
        const salaryEl = card.querySelector('.job_salary, .salary');
        const easyApplyEl = card.querySelector('.one_click_apply, .quick-apply, [data-testid="quick-apply"]');

        let url = '';
        const linkEl = card.querySelector('a[href*="/job/"], a[href*="/jobs/"]');
        if (linkEl) {
            url = linkEl.href;
            if (!url.startsWith('http')) url = 'https://www.ziprecruiter.com' + linkEl.getAttribute('href');
        }

        if (titleEl && url) {
            jobs.push({
                title: titleEl.textContent.trim(),
                company: companyEl ? companyEl.textContent.trim() : '',
                location: locationEl ? locationEl.textContent.trim() : '',
                url: url,
                salary: salaryEl ? salaryEl.textContent.trim() : '',
                easy_apply: !!easyApplyEl,
                description: ''
            });
        }
    });
    return JSON.stringify(jobs);
})()"""

        # Initial search task
        initial_task = f"""Search for jobs on ZipRecruiter:

1. Go to ZipRecruiter: {self.jobs_url}
2. Search for "{query}" in "{location}"
3. Apply filters:
   {"- Remote jobs" if filters.get('remote') else ""}
   {"- Quick Apply jobs" if filters.get('easy_apply') else ""}
4. Wait 3 seconds for results to load
5. Scroll down slowly to load all job listings
6. Wait 2 seconds after scrolling
7. Execute this JavaScript to extract jobs:
{js_extract}

Return the JSON array of jobs from this first page.
"""

        async def fetch_page(page_num: int) -> List[Dict[str, Any]]:
            """Fetch a single page of results."""
            if page_num == 0:
                # First page - do initial search
                result = await self.agent.execute_task(initial_task, max_steps=25)
            else:
                # Subsequent pages - use URL pagination
                page_number = page_num + 1  # ZipRecruiter uses 1-based page numbers
                page_task = f"""Navigate to page {page_number} of ZipRecruiter job search results:

1. Add &page={page_number} to the current search URL
2. Navigate to that URL
3. Wait 3 seconds for the page to fully load
4. Scroll down slowly to load all job listings
5. Wait 2 seconds after scrolling
6. Execute this JavaScript to extract jobs:
{js_extract}

Return the JSON array of jobs from this page.
"""
                result = await self.agent.execute_task(page_task, max_steps=20)

            return self._extract_json_from_result(result)

        # Use pagination helper with early stopping
        logger.info(f"[ZipRecruiter] Starting search: '{query}' in '{location}' (max {max_pages} pages)")
        data = await self._paginated_search(
            execute_page_fn=fetch_page,
            max_pages=max_pages,
            min_results_threshold=3,
            consecutive_empty_limit=2,
        )

        # Convert to JobListing objects
        jobs = []
        for item in data:
            if not item.get("url"):
                continue
            job = JobListing(
                id=self._generate_job_id(item.get("url", "")),
                platform=self.platform_name,
                title=item.get("title", ""),
                company=item.get("company", ""),
                location=item.get("location", ""),
                url=item.get("url", ""),
                description=item.get("description", ""),
                salary=item.get("salary"),
                easy_apply=item.get("easy_apply", item.get("quick_apply", False)),
                is_remote=self._is_remote(item.get("location", "")),
                raw_data=item,
            )
            jobs.append(job)

        logger.info(f"[ZipRecruiter] Search complete: {len(jobs)} jobs found")
        return jobs

    async def get_job_details(self, job: JobListing) -> JobListing:
        """Get full ZipRecruiter job details."""
        result = await self.agent.get_job_details(job.url)
        if result:
            job.description = result.get("description", job.description)
            job.requirements = result.get("requirements")
            job.salary = result.get("salary")
        return job

    async def apply(
        self,
        job: JobListing,
        applicant_data: Dict[str, str],
        resume_path: str,
        cover_letter: Optional[str] = None,
    ) -> ApplicationResult:
        """Apply to ZipRecruiter job."""
        result = await self.agent.apply_to_job(
            job.url, applicant_data, resume_path, cover_letter
        )
        return ApplicationResult(
            success=result.success,
            job_id=job.id,
            platform=self.platform_name,
            message="Application submitted" if result.success else "Application failed",
            errors=result.errors,
        )
