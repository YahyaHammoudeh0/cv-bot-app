"""Wellfound (AngelList) job platform adapter."""

import logging
from typing import List, Dict, Any, Optional
from .base_platform import BasePlatform, JobListing, ApplicationResult
from config.platforms import get_platform_config

logger = logging.getLogger(__name__)


class WellfoundPlatform(BasePlatform):
    """Wellfound (AngelList) startup job platform automation."""

    def __init__(self, browser_agent, config: Dict[str, Any]):
        super().__init__(browser_agent, config)
        self._platform_config = get_platform_config("wellfound")

    @property
    def platform_name(self) -> str:
        return "wellfound"

    @property
    def base_url(self) -> str:
        return "https://wellfound.com"

    @property
    def jobs_url(self) -> str:
        return "https://wellfound.com/jobs"

    async def search_jobs(
        self,
        query: str,
        location: str,
        filters: Optional[Dict[str, Any]] = None,
    ) -> List[JobListing]:
        """Search Wellfound startup jobs with pagination and early stopping."""
        filters = filters or {}

        # Get pagination config - no more hardcoding!
        max_pages = filters.get("max_pages", self._platform_config.max_pages)

        # JavaScript to extract job listings from Wellfound
        js_extract = """(function() {
    const jobs = [];
    const cards = document.querySelectorAll('[data-test="StartupResult"], .styles_component__1c6JC, div[class*="job-listing"]');
    cards.forEach(card => {
        const titleEl = card.querySelector('[data-test="JobTitle"], a[href*="/jobs/"], h2');
        const companyEl = card.querySelector('[data-test="StartupName"], .styles_startup__O6e5Z, a[href*="/company/"]');
        const locationEl = card.querySelector('[data-test="Location"], .styles_location__');
        const salaryEl = card.querySelector('[data-test="Salary"], .styles_compensation__');

        let url = '';
        const linkEl = card.querySelector('a[href*="/jobs/"]');
        if (linkEl) {
            url = linkEl.href;
            if (!url.startsWith('http')) url = 'https://wellfound.com' + linkEl.getAttribute('href');
        }

        if (titleEl && url) {
            jobs.push({
                title: titleEl.textContent.trim(),
                company: companyEl ? companyEl.textContent.trim() : '',
                location: locationEl ? locationEl.textContent.trim() : '',
                url: url,
                salary: salaryEl ? salaryEl.textContent.trim() : '',
                description: ''
            });
        }
    });
    return JSON.stringify(jobs);
})()"""

        # Initial search task
        initial_task = f"""Search for startup jobs on Wellfound:

1. Go to Wellfound Jobs: {self.jobs_url}
2. Click on the job title/role search field
3. Type "{query}"
4. IMPORTANT: Wait for dropdown suggestions to appear, then click on the first matching suggestion
5. Click on the location search field
6. Type "{location}"
7. Wait for dropdown suggestions, then click on "{location}" or "Remote"
8. Click the Search button
{"9. Enable 'Remote' filter if available" if filters.get('remote') else ""}
{"10. Enable 'Visa sponsorship' filter if available" if filters.get('visa_sponsorship') else ""}
11. Wait 3 seconds for results to load
12. Scroll down slowly to load all job listings on this page
13. Wait 2 seconds after scrolling
14. Execute this JavaScript to extract jobs:
{js_extract}

Return the JSON array of jobs from this first page.
"""

        async def fetch_page(page_num: int) -> List[Dict[str, Any]]:
            """Fetch a single page of results."""
            if page_num == 0:
                # First page - do initial search
                result = await self.agent.execute_task(initial_task, max_steps=30)
            else:
                # Subsequent pages - use URL pagination
                page_number = page_num + 1  # Wellfound uses 1-based page numbers
                page_task = f"""Navigate to page {page_number} of Wellfound job search results:

1. Add ?page={page_number} (or &page={page_number}) to the current URL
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
        logger.info(f"[Wellfound] Starting search: '{query}' in '{location}' (max {max_pages} pages)")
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
                easy_apply=True,  # Wellfound has built-in apply
                is_remote=self._is_remote(item.get("location", "")),
                raw_data=item,
            )
            jobs.append(job)

        logger.info(f"[Wellfound] Search complete: {len(jobs)} jobs found")
        return jobs

    async def get_job_details(self, job: JobListing) -> JobListing:
        """Get full Wellfound job details."""
        task = f"""Get full job details from Wellfound:

1. Navigate to: {job.url}
2. Extract:
   - Complete job description
   - Requirements and qualifications
   - Salary and equity details
   - Company info, funding stage, team size
   - Visa sponsorship information
   - Tech stack/skills required
   - Benefits and perks

Return as JSON with all fields.
"""

        result = await self.agent.execute_task(task, max_steps=15)

        if result.success and result.final_result:
            try:
                import json

                data = result.final_result
                if isinstance(data, str):
                    data = json.loads(data)

                job.description = data.get("description", job.description)
                job.requirements = data.get("requirements")
                job.salary = data.get("salary")
            except (json.JSONDecodeError, TypeError):
                pass

        return job

    async def apply(
        self,
        job: JobListing,
        applicant_data: Dict[str, str],
        resume_path: str,
        cover_letter: Optional[str] = None,
    ) -> ApplicationResult:
        """Apply to Wellfound job."""
        cover_letter_text = f"\n\nCover Letter:\n{cover_letter}" if cover_letter else ""

        task = f"""Apply to Wellfound startup job:

Job URL: {job.url}

Steps:
1. Navigate to the job posting
2. Click "Apply" or "Apply Now"
3. Fill in profile information:
   - Name: {applicant_data.get('name', '')}
   - Email: {applicant_data.get('email', '')}
   - Phone: {applicant_data.get('phone', '')}
   - LinkedIn: {applicant_data.get('linkedin', '')}
4. Upload resume from: {resume_path}
5. For work authorization: "Require visa sponsorship"
6. Fill any additional questions
{cover_letter_text}
7. Review and submit application
8. Confirm success

Return: {{"success": true/false, "message": "result"}}
"""

        result = await self.agent.execute_task(task, max_steps=40)

        return ApplicationResult(
            success=result.success,
            job_id=job.id,
            platform=self.platform_name,
            message=str(result.final_result) if result.final_result else "Wellfound application processed",
            errors=result.errors,
        )
