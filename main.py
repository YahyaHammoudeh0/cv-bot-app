"""Main entry point for CV Bot - Automated Job Application System."""

import asyncio
from typing import List, Optional, Dict, Any
from pathlib import Path

from rich.console import Console
from rich.table import Table
from rich.progress import Progress, SpinnerColumn, TextColumn

from config.settings import settings
from config.platforms import get_platform_config, get_all_platforms
from database.models import init_db, Job
from resume.latex_parser import parse_resume
from cover_letter.generator import CoverLetterGenerator, CoverLetterVariant
from bouncer.visa_rules import Bouncer, create_bouncer
from core.llm_client import create_llm_client
from core.browser_agent import create_browser_agent
from core.rate_limiter import create_rate_limiter
from tracker.application_tracker import create_tracker
from platforms.base_platform import JobListing
from platforms.linkedin import LinkedInPlatform
from platforms.indeed import IndeedPlatform
from platforms.glassdoor import GlassdoorPlatform
from platforms.wellfound import WellfoundPlatform
from platforms.ziprecruiter import ZipRecruiterPlatform
from platforms.bayt import BaytPlatform

console = Console()


class CVBot:
    """Main CV Bot application."""

    PLATFORM_CLASSES = {
        "linkedin": LinkedInPlatform,
        "indeed": IndeedPlatform,
        "glassdoor": GlassdoorPlatform,
        "wellfound": WellfoundPlatform,
        "ziprecruiter": ZipRecruiterPlatform,
        "bayt": BaytPlatform,
    }

    def __init__(self):
        """Initialize the CV Bot."""
        self.console = console

        # Initialize database
        init_db(settings.database_url)

        # Load components
        self.llm_client = create_llm_client()
        self.bouncer = create_bouncer()
        self.rate_limiter = create_rate_limiter()
        self.tracker = create_tracker()
        self.browser_agent = None  # Lazy initialization

        # Parse resume
        resume_path = Path("data/resume_faangpath.tex")
        if resume_path.exists():
            self.parsed_resume = parse_resume(str(resume_path)).to_dict()
        else:
            self.parsed_resume = None
            console.print("[yellow]Warning: Resume file not found[/yellow]")

        # Cover letter generator
        if self.parsed_resume:
            self.cover_letter_gen = CoverLetterGenerator(
                self.llm_client, self.parsed_resume
            )
        else:
            self.cover_letter_gen = None

        self.platforms: Dict[str, Any] = {}

    async def _get_browser_agent(self):
        """Lazy initialization of browser agent."""
        if self.browser_agent is None:
            self.browser_agent = create_browser_agent()
        return self.browser_agent

    async def _get_platform(self, platform_name: str):
        """Get or create a platform adapter."""
        if platform_name not in self.platforms:
            if platform_name not in self.PLATFORM_CLASSES:
                raise ValueError(f"Unknown platform: {platform_name}")

            browser_agent = await self._get_browser_agent()
            config = get_platform_config(platform_name)
            platform_class = self.PLATFORM_CLASSES[platform_name]
            self.platforms[platform_name] = platform_class(
                browser_agent, config.__dict__
            )

        return self.platforms[platform_name]

    async def search_jobs(
        self,
        platforms: Optional[List[str]] = None,
        query: Optional[str] = None,
        location: Optional[str] = None,
        filters: Optional[Dict[str, Any]] = None,
    ) -> List[JobListing]:
        """
        Search for jobs across platforms.

        Args:
            platforms: List of platform names (default: all)
            query: Job search query (default: from settings)
            location: Location filter (default: from settings)
            filters: Additional filters

        Returns:
            List of discovered jobs
        """
        platforms = platforms or get_all_platforms()
        query = query or settings.target_roles_list[0]
        location = location or settings.target_locations_list[0]
        filters = filters or {}

        all_jobs = []

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=self.console,
        ) as progress:
            for platform_name in platforms:
                task = progress.add_task(
                    f"Searching {platform_name}...", total=None
                )

                try:
                    platform = await self._get_platform(platform_name)
                    jobs = await platform.search_jobs(query, location, filters)

                    for job in jobs:
                        # Add to database
                        self.tracker.add_job(job)
                        all_jobs.append(job)

                    progress.update(
                        task,
                        description=f"[green]{platform_name}: Found {len(jobs)} jobs[/green]",
                    )

                except Exception as e:
                    progress.update(
                        task,
                        description=f"[red]{platform_name}: Error - {str(e)[:50]}[/red]",
                    )

        self.console.print(f"\n[bold]Total jobs found: {len(all_jobs)}[/bold]")
        return all_jobs

    async def search_jobs_parallel(
        self,
        platforms: Optional[List[str]] = None,
        queries: Optional[List[str]] = None,
        location: Optional[str] = None,
        filters: Optional[Dict[str, Any]] = None,
        max_concurrent: int = 1,
    ) -> List[JobListing]:
        """
        Search for jobs across multiple queries and platforms.

        Note: Due to browser-use session management, searches run sequentially
        to avoid CDP connection issues. The browser session is shared across searches.

        Args:
            platforms: List of platform names (default: all)
            queries: List of job queries (e.g., ["Software Engineer", "Backend Developer", "ML Engineer"])
            location: Location filter (default: from settings)
            filters: Additional filters
            max_concurrent: Not currently used (kept for API compatibility)

        Returns:
            List of discovered jobs (deduplicated)
        """
        platforms = platforms or get_all_platforms()
        queries = queries or settings.target_roles_list
        location = location or settings.target_locations_list[0]
        filters = filters or {}

        all_jobs = []
        seen_urls = set()

        # Create search tasks for each platform+query combination
        search_tasks = []
        for platform_name in platforms:
            for query in queries:
                search_tasks.append((platform_name, query))

        self.console.print(f"[bold blue]Sequential Search: {len(search_tasks)} searches ({len(platforms)} platforms × {len(queries)} queries)[/bold blue]")
        self.console.print(f"Queries: {', '.join(queries)}")
        self.console.print(f"Platforms: {', '.join(platforms)}\n")

        # Run searches sequentially to avoid browser session issues
        for platform_name, query in search_tasks:
            try:
                self.console.print(f"[cyan]Starting: {query} on {platform_name}[/cyan]")
                platform = await self._get_platform(platform_name)
                jobs = await platform.search_jobs(query, location, filters)
                self.console.print(f"[green]✓ {platform_name}/{query}: Found {len(jobs)} jobs[/green]")

                # Collect and deduplicate
                for job in jobs:
                    if job.url not in seen_urls:
                        seen_urls.add(job.url)
                        self.tracker.add_job(job)
                        all_jobs.append(job)

            except Exception as e:
                self.console.print(f"[red]✗ {platform_name}/{query}: Error - {str(e)[:50]}[/red]")

        self.console.print(f"\n[bold]Total unique jobs found: {len(all_jobs)}[/bold]")
        return all_jobs

    async def analyze_jobs(self, jobs: List[JobListing]) -> List[JobListing]:
        """
        Analyze jobs through the Bouncer system.

        Args:
            jobs: List of jobs to analyze

        Returns:
            List of eligible jobs
        """
        eligible_jobs = []

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=self.console,
        ) as progress:
            task = progress.add_task("Analyzing jobs...", total=len(jobs))

            for job in jobs:
                job_data = {
                    "title": job.title,
                    "company": job.company,
                    "location": job.location,
                    "description": job.description,
                    "requirements": job.requirements or "",
                }

                decision = await self.bouncer.check_async(job_data)

                # Record bouncer result
                db_job = (
                    self.tracker.session.query(Job).filter(Job.url == job.url).first()
                )
                if db_job:
                    self.tracker.record_bouncer_result(db_job, decision.to_dict())

                if decision.eligible:
                    eligible_jobs.append(job)
                    progress.update(
                        task,
                        advance=1,
                        description=f"[green]Eligible: {job.title} @ {job.company}[/green]",
                    )
                else:
                    progress.update(
                        task,
                        advance=1,
                        description=f"[red]Rejected: {job.title} - {decision.reason[:40]}[/red]",
                    )

        self.console.print(
            f"\n[bold]Eligible jobs: {len(eligible_jobs)}/{len(jobs)}[/bold]"
        )
        return eligible_jobs

    async def apply_to_job(
        self,
        job: JobListing,
        generate_cover_letter: bool = True,
    ) -> bool:
        """
        Apply to a single job.

        Args:
            job: Job to apply to
            generate_cover_letter: Whether to generate a cover letter

        Returns:
            True if application successful
        """
        # Check rate limits
        can_apply = await self.rate_limiter.wait_if_needed()
        if not can_apply:
            self.console.print(
                "[yellow]Daily application limit reached. Try again tomorrow.[/yellow]"
            )
            return False

        # Generate cover letter
        cover_letter = None
        if generate_cover_letter and self.cover_letter_gen:
            try:
                job_data = {
                    "title": job.title,
                    "company": job.company,
                    "description": job.description,
                }
                result = self.cover_letter_gen.generate(
                    job_data, CoverLetterVariant.STANDARD
                )
                cover_letter = result.content
            except Exception as e:
                self.console.print(
                    f"[yellow]Cover letter generation failed: {e}[/yellow]"
                )

        # Get platform and apply
        platform = await self._get_platform(job.platform)
        applicant_data = settings.applicant_data
        resume_path = "data/resume_faangpath.tex"  # TODO: Generate PDF

        self.console.print(f"Applying to: [bold]{job.title}[/bold] @ {job.company}")

        result = await platform.apply(job, applicant_data, resume_path, cover_letter)

        # Record application
        db_job = self.tracker.session.query(Job).filter(Job.url == job.url).first()
        if db_job:
            self.tracker.record_application(
                db_job,
                result,
                resume_path,
                cover_letter,
                "standard" if cover_letter else None,
            )

        # Record action for rate limiting
        self.rate_limiter.record_action()

        if result.success:
            self.console.print(f"[green]Successfully applied to {job.title}![/green]")
        else:
            self.console.print(
                f"[red]Failed to apply: {result.message}[/red]"
            )

        return result.success

    async def run_batch(
        self,
        platforms: Optional[List[str]] = None,
        max_applications: Optional[int] = None,
        query: Optional[str] = None,
        location: Optional[str] = None,
    ):
        """
        Run a batch job application session.

        Args:
            platforms: Platforms to search
            max_applications: Maximum applications this session
            query: Job search query
            location: Location filter
        """
        max_applications = max_applications or settings.daily_application_limit

        self.console.print("[bold blue]CV Bot - Automated Job Application[/bold blue]")
        self.console.print(f"Target: {query or settings.target_roles_list[0]}")
        self.console.print(f"Location: {location or settings.target_locations_list[0]}")
        self.console.print(f"Max applications: {max_applications}\n")

        # Step 1: Search for jobs
        self.console.print("[bold]Step 1: Searching for jobs...[/bold]")
        jobs = await self.search_jobs(platforms, query, location)

        if not jobs:
            self.console.print("[yellow]No jobs found. Try different search terms.[/yellow]")
            return

        # Step 2: Analyze through Bouncer
        self.console.print("\n[bold]Step 2: Analyzing visa eligibility...[/bold]")
        eligible_jobs = await self.analyze_jobs(jobs)

        if not eligible_jobs:
            self.console.print(
                "[yellow]No eligible jobs found. All jobs were filtered by Bouncer.[/yellow]"
            )
            return

        # Step 3: Apply to jobs
        self.console.print(f"\n[bold]Step 3: Applying to {min(len(eligible_jobs), max_applications)} jobs...[/bold]")

        applied_count = 0
        for job in eligible_jobs[:max_applications]:
            remaining = self.rate_limiter.get_remaining_today()
            if remaining <= 0:
                self.console.print(
                    "[yellow]Daily limit reached. Stopping.[/yellow]"
                )
                break

            success = await self.apply_to_job(job)
            if success:
                applied_count += 1

        # Summary
        self.console.print("\n[bold]Session Summary:[/bold]")
        stats = self.tracker.get_stats()
        self._print_stats(stats)

    def _print_stats(self, stats: Dict[str, Any]):
        """Print statistics table."""
        table = Table(title="Application Statistics")
        table.add_column("Metric", style="cyan")
        table.add_column("Value", style="green")

        table.add_row("Total Jobs Discovered", str(stats["total_jobs_discovered"]))
        table.add_row("Applications Submitted", str(stats["applications_submitted"]))
        table.add_row("Interviews", str(stats["interviews"]))
        table.add_row("Offers", str(stats["offers"]))
        table.add_row("Success Rate", f"{stats['success_rate']:.1%}")

        self.console.print(table)

    async def close(self):
        """Clean up resources."""
        if self.browser_agent:
            await self.browser_agent.close()


async def main():
    """Main entry point."""
    bot = CVBot()

    try:
        await bot.run_batch(
            platforms=["linkedin", "indeed", "wellfound"],
            max_applications=10,
        )
    finally:
        await bot.close()


if __name__ == "__main__":
    asyncio.run(main())
