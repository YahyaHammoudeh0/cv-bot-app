"""Abstract base class for job platforms."""

from abc import ABC, abstractmethod
from typing import List, Dict, Any, Optional, Callable, Awaitable
from dataclasses import dataclass, field
from datetime import datetime
import logging


@dataclass
class JobListing:
    """Job listing data structure."""

    id: str
    platform: str
    title: str
    company: str
    location: str
    url: str
    description: str = ""
    requirements: Optional[str] = None
    salary: Optional[str] = None
    posted_date: Optional[datetime] = None
    discovered_date: datetime = field(default_factory=datetime.utcnow)
    easy_apply: bool = False
    is_remote: bool = False
    raw_data: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "id": self.id,
            "platform": self.platform,
            "title": self.title,
            "company": self.company,
            "location": self.location,
            "url": self.url,
            "description": self.description,
            "requirements": self.requirements,
            "salary": self.salary,
            "posted_date": self.posted_date.isoformat() if self.posted_date else None,
            "discovered_date": self.discovered_date.isoformat(),
            "easy_apply": self.easy_apply,
            "is_remote": self.is_remote,
        }


@dataclass
class ApplicationResult:
    """Result of a job application."""

    success: bool
    job_id: str
    platform: str
    message: str
    confirmation_number: Optional[str] = None
    errors: List[str] = field(default_factory=list)
    applied_at: datetime = field(default_factory=datetime.utcnow)


class BasePlatform(ABC):
    """Abstract base class for job platforms."""

    def __init__(self, browser_agent, config: Dict[str, Any]):
        """
        Initialize the platform adapter.

        Args:
            browser_agent: BrowserAgent instance
            config: Platform-specific configuration
        """
        self.agent = browser_agent
        self.config = config
        self.name = self.__class__.__name__.lower().replace("platform", "")

    @property
    @abstractmethod
    def platform_name(self) -> str:
        """Get the platform name."""
        pass

    @property
    @abstractmethod
    def base_url(self) -> str:
        """Get the platform base URL."""
        pass

    @property
    @abstractmethod
    def jobs_url(self) -> str:
        """Get the jobs search URL."""
        pass

    @abstractmethod
    async def search_jobs(
        self,
        query: str,
        location: str,
        filters: Optional[Dict[str, Any]] = None,
    ) -> List[JobListing]:
        """
        Search for jobs matching criteria.

        Args:
            query: Job search query
            location: Location filter
            filters: Additional filters (remote, easy_apply, etc.)

        Returns:
            List of JobListing objects
        """
        pass

    @abstractmethod
    async def get_job_details(self, job: JobListing) -> JobListing:
        """
        Fetch full job details.

        Args:
            job: JobListing with basic info

        Returns:
            JobListing with full details
        """
        pass

    @abstractmethod
    async def apply(
        self,
        job: JobListing,
        applicant_data: Dict[str, str],
        resume_path: str,
        cover_letter: Optional[str] = None,
    ) -> ApplicationResult:
        """
        Submit application for a job.

        Args:
            job: Job to apply to
            applicant_data: Applicant information
            resume_path: Path to resume file
            cover_letter: Optional cover letter text

        Returns:
            ApplicationResult with status
        """
        pass

    async def login(self, credentials: Optional[Dict[str, str]] = None) -> bool:
        """
        Login to the platform.

        Args:
            credentials: Optional login credentials

        Returns:
            True if login successful
        """
        return await self.agent.login_to_platform(self.platform_name, credentials)

    def _generate_job_id(self, url: str) -> str:
        """Generate a unique job ID from URL."""
        import hashlib

        return f"{self.platform_name}_{hashlib.md5(url.encode()).hexdigest()[:12]}"

    def _is_remote(self, location: str, description: str = "") -> bool:
        """Check if job is remote."""
        text = f"{location} {description}".lower()
        remote_keywords = ["remote", "work from home", "wfh", "anywhere", "distributed"]
        return any(kw in text for kw in remote_keywords)

    def _extract_json_from_result(self, result) -> List[Dict[str, Any]]:
        """Extract JSON array from browser agent result, handling markdown code blocks."""
        import json
        import re

        if not result or not result.final_result:
            return []

        text = str(result.final_result)

        # Try to extract JSON from markdown code block first
        json_match = re.search(r'```(?:json)?\s*([\s\S]*?)```', text)
        if json_match:
            text = json_match.group(1).strip()

        # Try to find JSON array in the text
        if not text.startswith('['):
            # Look for array pattern
            array_match = re.search(r'\[\s*\{[\s\S]*\}\s*\]', text)
            if array_match:
                text = array_match.group(0)

        try:
            data = json.loads(text)
            if isinstance(data, list):
                return data
            elif isinstance(data, dict):
                return [data]
        except json.JSONDecodeError as e:
            logger = logging.getLogger(__name__)
            logger.warning(f"JSON parse failed in {self.platform_name}: {e}. Raw text (first 300 chars): {text[:300]}...")

        return []

    async def _paginated_search(
        self,
        execute_page_fn: Callable[[int], Awaitable[List[Dict[str, Any]]]],
        max_pages: int = 10,
        min_results_threshold: int = 2,
        consecutive_empty_limit: int = 2,
    ) -> List[Dict[str, Any]]:
        """
        Generic pagination with early stopping and deduplication.

        Args:
            execute_page_fn: Async function that takes page number and returns list of job dicts
            max_pages: Maximum pages to scrape
            min_results_threshold: Stop if fewer than this many NEW results on a page
            consecutive_empty_limit: Stop after this many near-empty pages in a row

        Returns:
            Deduplicated list of job dicts from all pages
        """
        logger = logging.getLogger(__name__)
        all_results: List[Dict[str, Any]] = []
        seen_urls: set = set()
        consecutive_empty = 0

        for page in range(max_pages):
            try:
                page_results = await execute_page_fn(page)
            except Exception as e:
                logger.warning(f"[{self.platform_name}] Page {page + 1} failed: {e}")
                consecutive_empty += 1
                if consecutive_empty >= consecutive_empty_limit:
                    logger.info(f"[{self.platform_name}] Stopping after {consecutive_empty} consecutive failures")
                    break
                continue

            # Deduplicate by URL
            new_results = []
            for r in page_results:
                url = r.get("url", "")
                if url and url not in seen_urls:
                    seen_urls.add(url)
                    new_results.append(r)

            logger.info(f"[{self.platform_name}] Page {page + 1}: {len(page_results)} total, {len(new_results)} new unique jobs")

            # Early stopping check
            if len(new_results) < min_results_threshold:
                consecutive_empty += 1
                logger.info(f"[{self.platform_name}] Page {page + 1} near-empty ({consecutive_empty}/{consecutive_empty_limit})")
                if consecutive_empty >= consecutive_empty_limit:
                    logger.info(f"[{self.platform_name}] Early stopping after {page + 1} pages (consecutive empty pages)")
                    break
            else:
                consecutive_empty = 0
                all_results.extend(new_results)

        logger.info(f"[{self.platform_name}] Pagination complete: {len(all_results)} total unique jobs from {page + 1} pages")
        return all_results
