"""Platform-specific configurations for job boards."""

from dataclasses import dataclass
from typing import Dict


@dataclass
class PlatformConfig:
    """Configuration for a job platform."""

    name: str
    base_url: str
    jobs_url: str
    daily_limit: int
    min_delay: float
    max_delay: float
    requires_login: bool
    has_easy_apply: bool = False
    bot_tolerance: str = "low"  # low, medium, high
    # Pagination settings
    max_pages: int = 10  # Default max pages to scrape
    jobs_per_page: int = 25  # Expected jobs per page
    pagination_type: str = "page_param"  # "offset", "page_param", or "url_suffix"
    pagination_param: str = "page"  # Parameter name or URL pattern
    page_start_index: int = 1  # 0-based or 1-based pagination


PLATFORM_CONFIGS: Dict[str, PlatformConfig] = {
    "linkedin": PlatformConfig(
        name="LinkedIn",
        base_url="https://www.linkedin.com",
        jobs_url="https://www.linkedin.com/jobs/search",
        daily_limit=20,
        min_delay=3.0,
        max_delay=10.0,
        requires_login=True,
        has_easy_apply=True,
        bot_tolerance="low",
        max_pages=10,
        jobs_per_page=25,
        pagination_type="offset",
        pagination_param="start",
        page_start_index=0,
    ),
    "indeed": PlatformConfig(
        name="Indeed",
        base_url="https://www.indeed.com",
        jobs_url="https://www.indeed.com/jobs",
        daily_limit=30,
        min_delay=2.0,
        max_delay=6.0,
        requires_login=True,
        has_easy_apply=True,
        bot_tolerance="medium",
        max_pages=10,
        jobs_per_page=15,
        pagination_type="offset",
        pagination_param="start",
        page_start_index=0,
    ),
    "glassdoor": PlatformConfig(
        name="Glassdoor",
        base_url="https://www.glassdoor.com",
        jobs_url="https://www.glassdoor.com/Job/jobs.htm",
        daily_limit=25,
        min_delay=2.5,
        max_delay=7.0,
        requires_login=True,
        has_easy_apply=True,
        bot_tolerance="medium",
        max_pages=10,
        jobs_per_page=30,
        pagination_type="url_suffix",
        pagination_param="_IP{page}.htm",
        page_start_index=1,
    ),
    "wellfound": PlatformConfig(
        name="Wellfound",
        base_url="https://wellfound.com",
        jobs_url="https://wellfound.com/jobs",
        daily_limit=30,
        min_delay=2.0,
        max_delay=5.0,
        requires_login=True,
        has_easy_apply=True,
        bot_tolerance="high",
        max_pages=10,
        jobs_per_page=20,
        pagination_type="page_param",
        pagination_param="page",
        page_start_index=1,
    ),
    "ziprecruiter": PlatformConfig(
        name="ZipRecruiter",
        base_url="https://www.ziprecruiter.com",
        jobs_url="https://www.ziprecruiter.com/jobs-search",
        daily_limit=35,
        min_delay=1.5,
        max_delay=5.0,
        requires_login=True,
        has_easy_apply=True,
        bot_tolerance="high",
        max_pages=10,
        jobs_per_page=20,
        pagination_type="page_param",
        pagination_param="page",
        page_start_index=1,
    ),
    "bayt": PlatformConfig(
        name="Bayt",
        base_url="https://www.bayt.com",
        jobs_url="https://www.bayt.com/en/jobs/",
        daily_limit=30,
        min_delay=2.0,
        max_delay=6.0,
        requires_login=True,
        has_easy_apply=True,
        bot_tolerance="high",
        max_pages=10,
        jobs_per_page=20,
        pagination_type="page_param",
        pagination_param="page",
        page_start_index=1,
    ),
}


def get_platform_config(platform: str) -> PlatformConfig:
    """Get configuration for a specific platform."""
    platform = platform.lower()
    if platform not in PLATFORM_CONFIGS:
        raise ValueError(f"Unknown platform: {platform}")
    return PLATFORM_CONFIGS[platform]


def get_all_platforms() -> list[str]:
    """Get list of all supported platforms."""
    return list(PLATFORM_CONFIGS.keys())
