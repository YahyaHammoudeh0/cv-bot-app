"""Bayt job platform adapter (Middle East job board)."""

import logging
from typing import List, Dict, Any, Optional
from .base_platform import BasePlatform, JobListing, ApplicationResult
from config.platforms import get_platform_config

logger = logging.getLogger(__name__)


class BaytPlatform(BasePlatform):
    """Bayt Middle East job platform automation."""

    def __init__(self, browser_agent, config: Dict[str, Any]):
        super().__init__(browser_agent, config)
        self._platform_config = get_platform_config("bayt")

    @property
    def platform_name(self) -> str:
        return "bayt"

    @property
    def base_url(self) -> str:
        return "https://www.bayt.com"

    @property
    def jobs_url(self) -> str:
        return "https://www.bayt.com/en/jobs/"

    async def search_jobs(
        self,
        query: str,
        location: str,
        filters: Optional[Dict[str, Any]] = None,
    ) -> List[JobListing]:
        """Search Bayt jobs in Middle East with URL-based pagination and early stopping.

        Args:
            query: Job search query
            location: Location filter
            filters: Additional filters
        """
        filters = filters or {}

        # Get pagination config - no more hardcoding!
        max_pages = filters.get("max_pages", self._platform_config.max_pages)

        # Map common locations to Bayt's format
        location_mapping = {
            "uae": "united-arab-emirates",
            "dubai": "united-arab-emirates",
            "saudi": "saudi-arabia",
            "qatar": "qatar",
            "jordan": "jordan",
            "egypt": "egypt",
            "remote": "remote",
        }
        bayt_location = location_mapping.get(location.lower(), location.lower())

        # JavaScript to extract all job listings
        js_extract = """(function() {
    const jobs = [];
    const cards = document.querySelectorAll('[data-js-job], .jb-card, .has-pointer, li[id^="job_"]');
    cards.forEach(card => {
        const titleEl = card.querySelector('h2 a, .jb-title a, a[href*="/job/"]');
        const companyEl = card.querySelector('.jb-company, .company-name, [data-automation="company-name"]');
        const locationEl = card.querySelector('.jb-loc, .location, [data-automation="location"]');
        const salaryEl = card.querySelector('.jb-salary, .salary');

        let url = '';
        const linkEl = card.querySelector('a[href*="/job/"], h2 a');
        if (linkEl) {
            url = linkEl.href;
            if (!url.startsWith('http')) url = 'https://www.bayt.com' + linkEl.getAttribute('href');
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
        initial_task = f"""Search for jobs on Bayt:

1. Go to Bayt Jobs: {self.jobs_url}
2. Find the search input field and type "{query}"
3. Click the Search button to submit the search
4. Wait 3 seconds for results to load
5. Scroll down slowly to load all job listings
6. Wait 2 seconds after scrolling
7. Execute this JavaScript to extract all jobs:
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
                page_number = page_num + 1  # Bayt uses 1-based page numbers
                page_task = f"""Navigate to page {page_number} of Bayt job search results:

1. Add ?page={page_number} (or &page={page_number}) to the current search URL
2. Navigate to that URL
3. Wait 3 seconds for the page to fully load
4. Scroll down slowly to load all job listings
5. Wait 2 seconds after scrolling
6. Execute this JavaScript to extract all jobs:
{js_extract}

Return the JSON array of jobs from this page.
"""
                result = await self.agent.execute_task(page_task, max_steps=20)

            return self._extract_json_from_result(result)

        # Use pagination helper with early stopping
        logger.info(f"[Bayt] Starting search: '{query}' in '{location}' (max {max_pages} pages)")
        data = await self._paginated_search(
            execute_page_fn=fetch_page,
            max_pages=max_pages,
            min_results_threshold=3,
            consecutive_empty_limit=2,
        )

        # Convert to JobListing objects
        jobs = []
        for item in data:
            url = item.get("url", "")
            if not url:
                continue
            # Make relative URLs absolute
            if url.startswith("/"):
                url = f"{self.base_url}{url}"
            job = JobListing(
                id=self._generate_job_id(url),
                platform=self.platform_name,
                title=item.get("title", ""),
                company=item.get("company", ""),
                location=item.get("location", ""),
                url=url,
                description=item.get("description", ""),
                salary=item.get("salary"),
                easy_apply=True,  # Bayt has built-in apply
                is_remote=self._is_remote(item.get("location", "")),
                raw_data=item,
            )
            jobs.append(job)

        logger.info(f"[Bayt] Search complete: {len(jobs)} jobs found")
        return jobs

    async def get_job_details(self, job: JobListing) -> JobListing:
        """Get full Bayt job details."""
        task = f"""Get full job details from Bayt:

1. Navigate to: {job.url}
2. Extract:
   - Complete job description
   - Required skills and qualifications
   - Experience requirements
   - Education requirements
   - Salary and benefits
   - Company information
   - Visa/work permit information (if mentioned)
   - Application deadline

Return as JSON with all available fields.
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
        """Apply to Bayt job."""
        cover_letter_text = ""
        if cover_letter:
            cover_letter_text = f"""
7. If cover letter field exists, enter:
{cover_letter[:800]}
"""

        task = f"""Apply to Bayt job:

Job URL: {job.url}

Steps:
1. Navigate to the job posting
2. Click "Apply" or "Easy Apply"
3. Login if required (or continue as guest if possible)
4. Fill in application form:
   - Name: {applicant_data.get('name', '')}
   - Email: {applicant_data.get('email', '')}
   - Phone: {applicant_data.get('phone', '')}
   - Nationality: Jordanian
5. Upload resume/CV from: {resume_path}
6. For visa status questions: "Require work permit/visa"
{cover_letter_text}
8. Answer any additional screening questions
9. Review and submit application
10. Confirm successful submission

Return: {{"success": true/false, "message": "result details"}}
"""

        result = await self.agent.execute_task(task, max_steps=40)

        return ApplicationResult(
            success=result.success,
            job_id=job.id,
            platform=self.platform_name,
            message=str(result.final_result) if result.final_result else "Bayt application processed",
            errors=result.errors,
        )
