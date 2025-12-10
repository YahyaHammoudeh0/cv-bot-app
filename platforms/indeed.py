"""Indeed job platform adapter."""

import logging
from typing import List, Dict, Any, Optional
from .base_platform import BasePlatform, JobListing, ApplicationResult
from config.platforms import get_platform_config

logger = logging.getLogger(__name__)


class IndeedPlatform(BasePlatform):
    """Indeed job platform automation."""

    def __init__(self, browser_agent, config: Dict[str, Any]):
        super().__init__(browser_agent, config)
        self._platform_config = get_platform_config("indeed")

    @property
    def platform_name(self) -> str:
        return "indeed"

    @property
    def base_url(self) -> str:
        return "https://www.indeed.com"

    @property
    def jobs_url(self) -> str:
        return "https://www.indeed.com/jobs"

    async def search_jobs(
        self,
        query: str,
        location: str,
        filters: Optional[Dict[str, Any]] = None,
    ) -> List[JobListing]:
        """Search Indeed jobs with URL-based pagination and early stopping."""
        filters = filters or {}

        # Get pagination config - no more hardcoding!
        max_pages = filters.get("max_pages", self._platform_config.max_pages)
        jobs_per_page = self._platform_config.jobs_per_page

        filter_instructions = []
        if filters.get("remote"):
            filter_instructions.append("Filter by 'Remote' job type")
        if filters.get("easy_apply"):
            filter_instructions.append("Filter by 'Easily apply' jobs")
        if filters.get("date_posted"):
            filter_instructions.append(f"Filter by 'Date posted: {filters['date_posted']}'")
        filter_text = "\n".join(f"- {f}" for f in filter_instructions)

        # JavaScript to extract all job listings
        js_extract = """(function() {
    const jobs = [];
    const cards = document.querySelectorAll('.job_seen_beacon, .jobsearch-ResultsList > li, [data-jk]');
    cards.forEach(card => {
        const titleEl = card.querySelector('.jobTitle, h2.jobTitle a, a[data-jk]');
        const companyEl = card.querySelector('.companyName, [data-testid="company-name"]');
        const locationEl = card.querySelector('.companyLocation, [data-testid="text-location"]');
        const salaryEl = card.querySelector('.salary-snippet-container, .estimated-salary, [data-testid="attribute_snippet_testid"]');
        const easyApplyEl = card.querySelector('.iaLabel, .easily-apply-badge');

        let url = '';
        const linkEl = card.querySelector('a[href*="/viewjob"], a[data-jk], h2.jobTitle a');
        if (linkEl) {
            url = linkEl.href;
            if (!url.startsWith('http')) url = 'https://www.indeed.com' + url;
        }

        if (titleEl && url) {
            jobs.push({
                title: titleEl.textContent.trim(),
                company: companyEl ? companyEl.textContent.trim() : '',
                location: locationEl ? locationEl.textContent.trim() : '',
                url: url.split('&')[0],
                easy_apply: !!easyApplyEl,
                salary: salaryEl ? salaryEl.textContent.trim() : '',
                description: ''
            });
        }
    });
    return JSON.stringify(jobs);
})()"""

        # Initial search task
        initial_task = f"""Search for jobs on Indeed:

1. Go to Indeed: {self.jobs_url}
2. Enter "{query}" in the "What" field
3. Enter "{location}" in the "Where" field
4. Click "Find jobs"
{f"5. Apply filters:{chr(10)}{filter_text}" if filter_instructions else ""}
6. Wait 3 seconds for results to load
7. Scroll down slowly to load all job listings
8. Wait 2 seconds after scrolling
9. Execute this JavaScript to extract all jobs:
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
                start = page_num * jobs_per_page
                page_task = f"""Navigate to the next page of Indeed job search results:

1. Take the current search URL and add &start={start} parameter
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
        logger.info(f"[Indeed] Starting search: '{query}' in '{location}' (max {max_pages} pages)")
        data = await self._paginated_search(
            execute_page_fn=fetch_page,
            max_pages=max_pages,
            min_results_threshold=3,
            consecutive_empty_limit=2,
        )

        # Convert to JobListing objects
        jobs = []
        for item in data:
            # Handle different key names (job_title vs title, full_job_url vs url, etc.)
            url = item.get("url") or item.get("full_job_url", "")
            if not url:
                continue
            job = JobListing(
                id=self._generate_job_id(url),
                platform=self.platform_name,
                title=item.get("title") or item.get("job_title", ""),
                company=item.get("company") or item.get("company_name", ""),
                location=item.get("location", ""),
                url=url,
                description=item.get("description") or item.get("description_snippet", ""),
                salary=item.get("salary"),
                easy_apply=item.get("easy_apply") or item.get("is_easily_apply", False),
                is_remote=self._is_remote(
                    item.get("location", ""), item.get("description", "")
                ),
                raw_data=item,
            )
            jobs.append(job)

        logger.info(f"[Indeed] Search complete: {len(jobs)} jobs found")
        return jobs

    async def get_job_details(self, job: JobListing) -> JobListing:
        """Get full Indeed job details."""
        task = f"""Get full job details from Indeed:

1. Navigate to: {job.url}
2. Wait for the full job description to load
3. Extract:
   - Complete job description
   - Requirements/qualifications
   - Salary and benefits
   - Company information
   - Any visa/work authorization mentions

Return as JSON:
{{"description": "...", "requirements": "...", "salary": "...", "benefits": "...", "visa_info": "..."}}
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
        """Apply to Indeed job."""
        cover_letter_step = ""
        if cover_letter:
            cover_letter_step = f"""
8. If there's a cover letter field, paste:
{cover_letter[:800]}
"""

        task = f"""Apply to Indeed job:

Job URL: {job.url}

Steps:
1. Navigate to the job posting
2. Click "Apply now" or "Apply on company site"
3. If Indeed Apply:
   - Fill in name: {applicant_data.get('name', '')}
   - Email: {applicant_data.get('email', '')}
   - Phone: {applicant_data.get('phone', '')}
   - Upload resume from: {resume_path}
4. If external site:
   - Fill the application form with applicant info
   - Upload resume
5. Answer screening questions:
   - Work authorization: "I will require sponsorship"
   - Experience: Answer based on qualifications
6. Review all information
7. Submit application
{cover_letter_step}

Return: {{"success": true/false, "message": "result details"}}
"""

        result = await self.agent.execute_task(task, max_steps=45)

        return ApplicationResult(
            success=result.success,
            job_id=job.id,
            platform=self.platform_name,
            message=str(result.final_result) if result.final_result else "Application processed",
            errors=result.errors,
        )
