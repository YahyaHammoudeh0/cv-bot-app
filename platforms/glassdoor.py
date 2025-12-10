"""Glassdoor job platform adapter."""

import logging
from typing import List, Dict, Any, Optional
from .base_platform import BasePlatform, JobListing, ApplicationResult
from config.platforms import get_platform_config

logger = logging.getLogger(__name__)


class GlassdoorPlatform(BasePlatform):
    """Glassdoor job platform automation."""

    def __init__(self, browser_agent, config: Dict[str, Any]):
        super().__init__(browser_agent, config)
        self._platform_config = get_platform_config("glassdoor")

    @property
    def platform_name(self) -> str:
        return "glassdoor"

    @property
    def base_url(self) -> str:
        return "https://www.glassdoor.com"

    @property
    def jobs_url(self) -> str:
        return "https://www.glassdoor.com/Job/jobs.htm"

    async def search_jobs(
        self,
        query: str,
        location: str,
        filters: Optional[Dict[str, Any]] = None,
    ) -> List[JobListing]:
        """Search Glassdoor jobs with URL-based pagination and early stopping."""
        filters = filters or {}

        # Get pagination config - no more hardcoding!
        max_pages = filters.get("max_pages", self._platform_config.max_pages)

        # JavaScript to extract job listings from Glassdoor
        js_extract = """(function() {
    const jobs = [];
    const cards = document.querySelectorAll('[data-test="jobListing"], .react-job-listing, li[data-id]');
    cards.forEach(card => {
        const titleEl = card.querySelector('[data-test="job-link"], .jobLink, a[href*="/job-listing/"]');
        const companyEl = card.querySelector('[data-test="employer-short-name"], .employer-name');
        const locationEl = card.querySelector('[data-test="location"], .location');
        const salaryEl = card.querySelector('[data-test="salary-estimate"], .salary-estimate');
        const easyApplyEl = card.querySelector('[data-test="easy-apply-tag"], .easy-apply');

        let url = '';
        const linkEl = card.querySelector('a[href*="/job-listing/"]');
        if (linkEl) {
            url = linkEl.href;
            if (!url.startsWith('http')) url = 'https://www.glassdoor.com' + linkEl.getAttribute('href');
        }

        if (titleEl && url) {
            jobs.push({
                title: titleEl.textContent.trim(),
                company: companyEl ? companyEl.textContent.trim() : '',
                location: locationEl ? locationEl.textContent.trim() : '',
                url: url.split('?')[0],
                salary: salaryEl ? salaryEl.textContent.trim() : '',
                easy_apply: !!easyApplyEl,
                description: ''
            });
        }
    });
    return JSON.stringify(jobs);
})()"""

        # Initial search task
        initial_task = f"""Search for jobs on Glassdoor:

1. Go to Glassdoor Jobs: {self.jobs_url}
2. Search for "{query}" in "{location}"
3. Apply filters if available:
   {"- Remote jobs only" if filters.get('remote') else ""}
   {"- Easy Apply" if filters.get('easy_apply') else ""}
4. Wait 3 seconds for results to load
5. Note the URL format - Glassdoor uses _IP1.htm, _IP2.htm, etc. for pagination
6. Scroll down slowly to load all job listings on this page
7. Wait 2 seconds after scrolling
8. Execute this JavaScript to extract jobs:
{js_extract}

Return the JSON array of jobs from this first page.
"""

        async def fetch_page(page_num: int) -> List[Dict[str, Any]]:
            """Fetch a single page of results."""
            if page_num == 0:
                # First page - do initial search
                result = await self.agent.execute_task(initial_task, max_steps=25)
            else:
                # Subsequent pages - use URL suffix pagination (_IP2.htm, _IP3.htm, etc.)
                page_number = page_num + 1  # Glassdoor uses 1-based page numbers
                page_task = f"""Navigate to page {page_number} of Glassdoor job search results:

1. Modify the current URL: change _IP1.htm to _IP{page_number}.htm
   (Or if no _IP in URL, add _IP{page_number}.htm before the .htm extension)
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
        logger.info(f"[Glassdoor] Starting search: '{query}' in '{location}' (max {max_pages} pages)")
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
                easy_apply=item.get("easy_apply", False),
                is_remote=self._is_remote(item.get("location", "")),
                raw_data=item,
            )
            jobs.append(job)

        logger.info(f"[Glassdoor] Search complete: {len(jobs)} jobs found")
        return jobs

    async def get_job_details(self, job: JobListing) -> JobListing:
        """Get full Glassdoor job details."""
        task = f"""Get full job details from Glassdoor:

1. Navigate to: {job.url}
2. Wait for the page to fully load
3. Extract:
   - Complete job description
   - Requirements/qualifications
   - Salary information (if available)
   - Company information
   - Any visa/work authorization mentions

Return as JSON:
{{"description": "...", "requirements": "...", "salary": "...", "visa_info": "..."}}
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
                job.salary = data.get("salary", job.salary)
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
        """Apply to Glassdoor job."""
        cover_letter_step = ""
        if cover_letter:
            cover_letter_step = f"""
7. If there's a cover letter field, paste:
{cover_letter[:800]}
"""

        task = f"""Apply to Glassdoor job:

Job URL: {job.url}

Steps:
1. Navigate to the job posting
2. Click "Apply" or "Easy Apply" button
3. Fill in required fields:
   - Name: {applicant_data.get('name', '')}
   - Email: {applicant_data.get('email', '')}
   - Phone: {applicant_data.get('phone', '')}
4. Upload resume from: {resume_path}
5. Answer screening questions:
   - Work authorization: "I will require sponsorship"
   - Experience: Answer based on qualifications
6. Review all information
{cover_letter_step}
8. Submit application

Return: {{"success": true/false, "message": "result details"}}
"""

        result = await self.agent.execute_task(task, max_steps=45)

        return ApplicationResult(
            success=result.success,
            job_id=job.id,
            platform=self.platform_name,
            message="Application submitted" if result.success else "Application failed",
            errors=result.errors,
        )
