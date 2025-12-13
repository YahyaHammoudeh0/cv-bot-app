"""LinkedIn job platform adapter - uses fast direct scraping for search, LLM for applying."""

import logging
import re
from typing import List, Dict, Any, Optional
from .base_platform import BasePlatform, JobListing, ApplicationResult
from .linkedin_fast import LinkedInFastScraper
from config.platforms import get_platform_config

logger = logging.getLogger(__name__)


class LinkedInPlatform(BasePlatform):
    """LinkedIn job platform - fast search with direct Playwright, LLM for applications."""

    def __init__(self, browser_agent, config: Dict[str, Any]):
        super().__init__(browser_agent, config)
        self._platform_config = get_platform_config("linkedin")
        self._fast_scraper: Optional[LinkedInFastScraper] = None

    @property
    def platform_name(self) -> str:
        return "linkedin"

    @property
    def base_url(self) -> str:
        return "https://www.linkedin.com"

    @property
    def jobs_url(self) -> str:
        return "https://www.linkedin.com/jobs/search"

    async def _get_fast_scraper(self) -> LinkedInFastScraper:
        """Get or create the fast scraper instance."""
        if self._fast_scraper is None:
            self._fast_scraper = LinkedInFastScraper(headless=self.config.get("headless", False))
            await self._fast_scraper.start()
        return self._fast_scraper

    async def search_jobs(
        self,
        query: str,
        location: str,
        filters: Optional[Dict[str, Any]] = None,
    ) -> List[JobListing]:
        """
        Search LinkedIn jobs using fast direct Playwright scraper.

        Much faster than LLM-based navigation - clicks through job cards
        and extracts details from right panel without page navigation.
        """
        filters = filters or {}

        # Get config
        max_pages = filters.get("max_pages", self._platform_config.max_pages)
        max_jobs = max_pages * self._platform_config.jobs_per_page

        logger.info(f"[LinkedIn] Fast search: '{query}' in '{location}' (max {max_jobs} jobs)")

        # Use fast scraper
        scraper = await self._get_fast_scraper()

        # Build filters for scraper
        scraper_filters = {}
        if filters.get("remote"):
            scraper_filters["remote"] = True
        if filters.get("easy_apply"):
            scraper_filters["easy_apply"] = True

        # Search with full details
        raw_jobs = await scraper.search_jobs(
            query=query,
            location=location,
            filters=scraper_filters,
            max_jobs=max_jobs,
            get_details=True,
        )

        # Convert to JobListing objects
        jobs = []
        for item in raw_jobs:
            job = JobListing(
                id=self._generate_job_id(item.get("url", "")),
                platform=self.platform_name,
                title=item.get("title", ""),
                company=item.get("company", ""),
                location=item.get("location", ""),
                url=item.get("url", ""),
                description=item.get("description", ""),
                easy_apply=item.get("easy_apply", False),
                is_remote=self._is_remote(
                    item.get("location", ""), item.get("description", "")
                ),
                salary=item.get("salary"),
                raw_data=item,
            )
            jobs.append(job)

        logger.info(f"[LinkedIn] Fast search complete: {len(jobs)} jobs found with details")
        return jobs

    async def scrape_easy_apply_questions(
        self,
        job: JobListing,
        resume_context: str = "",
    ) -> dict:
        """
        Scrape all questions from a LinkedIn Easy Apply form.
        
        Traverses the entire form (multiple pages), filling required fields
        to enable navigation, but STOPS before submitting.
        
        Args:
            job: The job listing to scrape questions from
            resume_context: User's resume text for generating answers
            
        Returns:
            Dict with 'questions' list and 'success' bool
        """
        if not job.easy_apply:
            return {"success": False, "error": "Job does not support Easy Apply", "questions": []}
        
        logger.info(f"[LinkedIn] Scraping Easy Apply questions for: {job.title} at {job.company}")
        
        # Build the prompt for the browser agent
        task = f"""Scrape ALL questions from a LinkedIn Easy Apply application form.

Job URL: {job.url}

CRITICAL SAFETY RULE: DO NOT SUBMIT THE APPLICATION. Stop when you see "Review" or "Submit application" button.

Steps:
1. Navigate to the job posting: {job.url}
2. Click the "Easy Apply" button to open the application modal
3. For EACH page of the application form:
   a. Extract ALL form fields (questions) you see:
      - Text inputs (label + current value if any)
      - Dropdowns/selects (label + all options)
      - Radio buttons (label + all options)
      - Checkboxes (label)
      - Text areas (label)
   b. For REQUIRED fields that block the "Next" button:
      - Fill with reasonable placeholder values to enable navigation
      - Use these defaults: phone="555-555-5555", years of experience="3"
   c. Click "Next" to proceed to the next page
   d. Repeat until you reach the final review/submit page
4. When you see "Review application" or "Submit application" - STOP IMMEDIATELY
5. Close the modal by clicking X or pressing Escape

Resume context for generating relevant answers:
{resume_context[:2000] if resume_context else "No resume provided"}

Return a JSON object with this EXACT structure:
{{
  "success": true,
  "pages_found": 3,
  "questions": [
    {{
      "page": 1,
      "label": "Phone number",
      "type": "text",
      "required": true,
      "options": null,
      "suggested_answer": "Your phone number",
      "confidence": "high"
    }},
    {{
      "page": 1,
      "label": "How many years of experience do you have with Python?",
      "type": "text",
      "required": true,
      "options": null,
      "suggested_answer": "5",
      "confidence": "medium"
    }},
    {{
      "page": 2,
      "label": "Are you authorized to work in the US?",
      "type": "radio",
      "required": true,
      "options": ["Yes", "No"],
      "suggested_answer": "Yes",
      "confidence": "low"
    }}
  ]
}}

For "confidence":
- "high" = answer is directly from resume or obvious
- "medium" = reasonable guess based on context
- "low" = pure guess, user should verify
"""

        try:
            result = await self.agent.execute_task(task, max_steps=60)
            
            if result.success and result.final_result:
                import json
                
                data = result.final_result
                if isinstance(data, str):
                    # Try to extract JSON from the response
                    json_match = re.search(r'\{[\s\S]*\}', data)
                    if json_match:
                        data = json.loads(json_match.group())
                    else:
                        return {
                            "success": False,
                            "error": "Could not parse response as JSON",
                            "questions": [],
                            "raw_response": data[:500]
                        }
                
                return {
                    "success": True,
                    "questions": data.get("questions", []),
                    "pages_found": data.get("pages_found", 0),
                    "job_title": job.title,
                    "company": job.company,
                }
            else:
                return {
                    "success": False,
                    "error": "Browser agent task failed",
                    "errors": result.errors,
                    "questions": []
                }
                
        except Exception as e:
            logger.error(f"[LinkedIn] Error scraping Easy Apply questions: {e}")
            return {
                "success": False,
                "error": str(e),
                "questions": []
            }


    async def get_job_details(self, job: JobListing) -> JobListing:
        """
        Get full job details - usually already have them from fast search.
        Falls back to LLM if description is missing.
        """
        # If we already have description from fast search, return as-is
        if job.description and len(job.description) > 100:
            return job

        # Fallback to LLM-based detail extraction
        logger.info(f"[LinkedIn] Getting additional details for {job.id}")

        task = f"""Get full details from LinkedIn job:

1. Navigate to: {job.url}
2. Wait for page to load completely
3. Click "Show more" on the job description if present
4. Extract:
   - Full job description
   - Requirements/qualifications section
   - Salary (if shown)
   - Any visa/sponsorship mentions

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
                job.salary = data.get("salary")
                if data.get("visa_info"):
                    job.description += f"\n\nVisa Info: {data['visa_info']}"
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
        """Apply to LinkedIn job using LLM agent (handles forms and questions)."""
        if job.easy_apply:
            return await self._easy_apply(job, applicant_data, resume_path, cover_letter)
        else:
            return await self._external_apply(
                job, applicant_data, resume_path, cover_letter
            )

    async def _easy_apply(
        self,
        job: JobListing,
        applicant_data: Dict[str, str],
        resume_path: str,
        cover_letter: Optional[str] = None,
    ) -> ApplicationResult:
        """Handle LinkedIn Easy Apply using LLM agent."""
        cover_letter_step = ""
        if cover_letter:
            cover_letter_step = f"""
- If there's a cover letter field, enter:
{cover_letter[:500]}...
"""

        task = f"""Apply to LinkedIn job using Easy Apply:

Job URL: {job.url}

Steps:
1. Navigate to the job posting
2. Click the "Easy Apply" button
3. Fill in required fields:
   - Phone: {applicant_data.get('phone', '')}
   - Email: {applicant_data.get('email', '')} (if editable)
4. Upload resume from: {resume_path}
5. For screening questions:
   - Work authorization: Select "I will need sponsorship now or in the future"
   - Experience questions: Answer based on resume
   - Willing to relocate: Yes
{cover_letter_step}
6. Click through each page (Next button)
7. Review on final page
8. Click "Submit application"
9. Confirm success (look for confirmation message)

Return: {{"success": true/false, "message": "confirmation or error"}}
"""

        result = await self.agent.execute_task(task, max_steps=40)

        if result.success:
            return ApplicationResult(
                success=True,
                job_id=job.id,
                platform=self.platform_name,
                message="Application submitted via Easy Apply",
            )
        else:
            return ApplicationResult(
                success=False,
                job_id=job.id,
                platform=self.platform_name,
                message="Easy Apply failed",
                errors=result.errors,
            )

    async def _external_apply(
        self,
        job: JobListing,
        applicant_data: Dict[str, str],
        resume_path: str,
        cover_letter: Optional[str] = None,
    ) -> ApplicationResult:
        """Handle external application (redirects to company site)."""
        task = f"""Apply to LinkedIn job (external application):

Job URL: {job.url}

Steps:
1. Navigate to the job posting
2. Click "Apply" button (will redirect to external site)
3. On the company's application page, fill in:
   - Name: {applicant_data.get('name', '')}
   - Email: {applicant_data.get('email', '')}
   - Phone: {applicant_data.get('phone', '')}
4. Upload resume from: {resume_path}
5. Fill any additional required fields
6. For work authorization, select sponsorship needed
7. Submit application
8. Return to LinkedIn

Return: {{"success": true/false, "message": "result"}}
"""

        result = await self.agent.execute_task(task, max_steps=50)

        return ApplicationResult(
            success=result.success,
            job_id=job.id,
            platform=self.platform_name,
            message=str(result.final_result) if result.final_result else "External apply",
            errors=result.errors,
        )

    async def close(self):
        """Clean up resources."""
        if self._fast_scraper:
            await self._fast_scraper.stop()
            self._fast_scraper = None
