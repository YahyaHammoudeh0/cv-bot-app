"""Browser-use integration with DeepSeek via OpenRouter."""

import asyncio
import logging
from typing import Dict, Any, Optional, List
from dataclasses import dataclass

from browser_use import Agent, Browser
from browser_use.browser.profile import BrowserProfile
from browser_use.llm.openrouter.chat import ChatOpenRouter

from utils.human_delay import HumanDelay, create_human_delay

logger = logging.getLogger(__name__)


@dataclass
class BrowserResult:
    """Result of a browser automation task."""

    success: bool
    steps: int
    final_result: Any
    errors: List[str]


class BrowserAgent:
    """Browser-use wrapper with DeepSeek integration and anti-detection."""

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://openrouter.ai/api/v1",
        model: str = "deepseek/deepseek-v3.2",
        headless: bool = False,
        user_data_dir: Optional[str] = None,
    ):
        """
        Initialize the browser agent.

        Args:
            api_key: OpenRouter API key
            base_url: API base URL
            model: Model identifier
            headless: Run browser in headless mode
            user_data_dir: Path to persistent browser profile
        """
        self.model = model

        # Detect if model supports vision (Gemini, Claude, GPT-4V do; DeepSeek doesn't)
        self.use_vision = any(x in model.lower() for x in ["gemini", "claude", "gpt-4", "gpt-4o"])

        # Initialize LLM for browser-use (using browser-use's native ChatOpenRouter)
        self.llm = ChatOpenRouter(
            model=model,
            api_key=api_key,
            base_url=base_url,
            temperature=0.7,
            http_referer="https://cv-bot.local",
        )

        # Convert user_data_dir to absolute path for consistent session persistence
        if user_data_dir:
            from pathlib import Path
            user_data_dir = str(Path(user_data_dir).absolute())
            logger.info(f"[Browser] Using persistent profile: {user_data_dir}")

        # Browser configuration with persistent profile
        self.browser_profile = BrowserProfile(
            headless=headless,
            disable_security=False,
            user_data_dir=user_data_dir,  # Pass directly in constructor
            channel="chrome",  # Use system Google Chrome for stability
        )

        self.headless = headless
        self.user_data_dir = user_data_dir
        self.human_delay = create_human_delay()

    async def _create_browser(self) -> Browser:
        """Create a new browser instance."""
        browser = Browser(browser_profile=self.browser_profile)
        await browser.start()
        return browser

    async def _close_browser(self, browser: Browser) -> None:
        """Safely close a browser instance."""
        try:
            await browser.stop()
        except Exception:
            pass

    async def execute_task(
        self,
        task: str,
        max_steps: int = 25,
    ) -> BrowserResult:
        """
        Execute a browser automation task.

        Creates a fresh browser for each task to avoid CDP disconnection issues.

        Args:
            task: Natural language task description
            max_steps: Maximum steps to take

        Returns:
            BrowserResult with success status and result
        """
        # Log task start (truncate long tasks)
        task_preview = task[:100] + "..." if len(task) > 100 else task
        logger.info(f"[Browser] Starting task (max {max_steps} steps): {task_preview}")

        # Create a fresh browser for this task
        browser = await self._create_browser()
        logger.debug("[Browser] Browser instance created")

        agent = Agent(
            task=task,
            llm=self.llm,
            browser_session=browser,
            use_vision=self.use_vision,  # Enable vision for Gemini/Claude/GPT-4
        )

        try:
            history = await agent.run(max_steps=max_steps)

            result = BrowserResult(
                success=history.is_successful(),
                steps=history.number_of_steps(),
                final_result=history.final_result(),
                errors=history.errors() if history.has_errors() else [],
            )

            if result.success:
                logger.info(f"[Browser] Task completed successfully in {result.steps} steps")
            else:
                logger.warning(f"[Browser] Task failed after {result.steps} steps. Errors: {result.errors}")

        except Exception as e:
            logger.error(f"[Browser] Task exception: {e}")
            result = BrowserResult(
                success=False,
                steps=0,
                final_result=None,
                errors=[str(e)],
            )

        finally:
            # Always close the browser after the task
            await self._close_browser(browser)
            logger.debug("[Browser] Browser instance closed")

        return result

    async def search_jobs(
        self,
        platform: str,
        query: str,
        location: str,
        filters: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, str]]:
        """
        Search for jobs on a platform.

        Args:
            platform: Platform name (linkedin, indeed, etc.)
            query: Job search query
            location: Location filter
            filters: Additional filters

        Returns:
            List of job listings
        """
        filter_instructions = ""
        if filters:
            if filters.get("remote"):
                filter_instructions += "\n- Filter for Remote jobs only"
            if filters.get("easy_apply"):
                filter_instructions += "\n- Filter for Easy Apply/Quick Apply only"
            if filters.get("experience_level"):
                filter_instructions += f"\n- Filter for {filters['experience_level']} level"
            if filters.get("date_posted"):
                filter_instructions += f"\n- Filter for jobs posted in last {filters['date_posted']}"

        task = f"""Search for jobs on {platform}:

1. Navigate to {platform}'s job search page
2. Search for "{query}" jobs in "{location}"
{filter_instructions}
3. Scroll through the first 15-20 results
4. For each job listing, extract:
   - Job title
   - Company name
   - Location
   - Job URL (full URL)
   - Whether it's Easy Apply/Quick Apply
   - Brief description snippet (first 100 chars)
5. Return the results as a JSON array

Return format:
[
  {{
    "title": "Software Engineer",
    "company": "Company Name",
    "location": "City, State",
    "url": "https://...",
    "easy_apply": true,
    "description": "..."
  }}
]
"""

        # Add human-like delay before searching
        await self.human_delay.random_delay()

        result = await self.execute_task(task, max_steps=30)

        if result.success and result.final_result:
            try:
                import json

                if isinstance(result.final_result, str):
                    return json.loads(result.final_result)
                return result.final_result
            except (json.JSONDecodeError, TypeError):
                return []

        return []

    async def get_job_details(self, job_url: str) -> Dict[str, str]:
        """
        Get full details of a job posting.

        Args:
            job_url: URL of the job posting

        Returns:
            Dict with full job details
        """
        task = f"""Get full details from this job posting:

1. Navigate to: {job_url}
2. Wait for the page to fully load
3. Extract ALL of the following information:
   - Job title
   - Company name
   - Location (including remote options)
   - Full job description
   - Requirements/qualifications
   - Salary information (if available)
   - Benefits (if listed)
   - Application deadline (if mentioned)
   - Any visa/sponsorship information

Return as JSON:
{{
  "title": "...",
  "company": "...",
  "location": "...",
  "description": "full description...",
  "requirements": "requirements text...",
  "salary": "...",
  "benefits": "...",
  "visa_info": "any sponsorship mentions..."
}}
"""

        await self.human_delay.medium_delay()

        result = await self.execute_task(task, max_steps=15)

        if result.success and result.final_result:
            try:
                import json

                if isinstance(result.final_result, str):
                    return json.loads(result.final_result)
                return result.final_result
            except (json.JSONDecodeError, TypeError):
                return {"url": job_url, "error": "Failed to parse job details"}

        return {"url": job_url, "error": "Failed to get job details"}

    async def apply_to_job(
        self,
        job_url: str,
        applicant_data: Dict[str, str],
        resume_path: str,
        cover_letter: Optional[str] = None,
    ) -> BrowserResult:
        """
        Apply to a job posting.

        Args:
            job_url: URL of the job posting
            applicant_data: Applicant information (name, email, phone, etc.)
            resume_path: Path to resume file
            cover_letter: Optional cover letter text

        Returns:
            BrowserResult with application status
        """
        cover_letter_instruction = ""
        if cover_letter:
            cover_letter_instruction = f"""
7. If there's a cover letter field, paste this cover letter:
---
{cover_letter}
---
"""

        task = f"""Apply to this job:

Job URL: {job_url}

Applicant Information:
- Name: {applicant_data.get('name', '')}
- Email: {applicant_data.get('email', '')}
- Phone: {applicant_data.get('phone', '')}
- LinkedIn: {applicant_data.get('linkedin', '')}

Steps:
1. Navigate to the job posting
2. Click the Apply button (or Easy Apply if available)
3. Fill in all required fields with the applicant information
4. Upload resume from: {resume_path}
5. For work authorization questions, select "Will require sponsorship"
6. For relocation questions, select "Yes, willing to relocate"
{cover_letter_instruction}
8. Answer any other screening questions appropriately based on the applicant info
9. Review all information before final submission
10. Submit the application
11. Confirm submission was successful

Important:
- Be careful with each step
- If asked about years of experience, estimate based on the resume
- If unsure about a question, skip it if optional or select the most appropriate answer
- Return success status and any confirmation message
"""

        # Longer delay before applying (looks more human)
        await self.human_delay.long_delay()

        return await self.execute_task(task, max_steps=40)

    async def login_to_platform(
        self,
        platform: str,
        credentials: Optional[Dict[str, str]] = None,
    ) -> bool:
        """
        Login to a job platform.

        Args:
            platform: Platform name
            credentials: Optional login credentials (email, password)

        Returns:
            True if login successful
        """
        # If using persistent profile, may already be logged in
        check_task = f"""
1. Navigate to {platform}
2. Check if already logged in (look for profile icon or account menu)
3. If already logged in, return "LOGGED_IN"
4. If not logged in, return "NOT_LOGGED_IN"
"""

        result = await self.execute_task(check_task, max_steps=10)

        if result.success and "LOGGED_IN" in str(result.final_result):
            return True

        if credentials:
            login_task = f"""
1. Navigate to {platform} login page
2. Enter email: {credentials.get('email', '')}
3. Enter password: {credentials.get('password', '')}
4. Click login button
5. Handle any 2FA if prompted (wait for user)
6. Confirm login successful
"""
            result = await self.execute_task(login_task, max_steps=15)
            return result.success

        return False

    async def close(self) -> None:
        """Cleanup method - browsers are now closed after each task."""
        pass  # No persistent browser to close


def create_browser_agent() -> BrowserAgent:
    """Create browser agent from settings."""
    from config.settings import settings

    return BrowserAgent(
        api_key=settings.openrouter_api_key,
        base_url=settings.openrouter_base_url,
        model=settings.llm_model,
        headless=settings.headless_mode,
        user_data_dir=settings.browser_profile_dir,
    )
