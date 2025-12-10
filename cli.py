#!/usr/bin/env python3
"""Command-line interface for CV Bot."""

import asyncio
import click
from rich.console import Console
from rich.table import Table

console = Console()


@click.group()
@click.version_option(version="1.0.0")
def cli():
    """CV Bot - Automated Job Application System.

    Apply to jobs automatically with AI-powered filtering and cover letters.
    """
    pass


@cli.command()
@click.option(
    "--platforms",
    "-p",
    multiple=True,
    help="Platforms to search (linkedin, indeed, glassdoor, wellfound, ziprecruiter, bayt)",
)
@click.option("--query", "-q", help="Job search query")
@click.option("--location", "-l", help="Location filter")
@click.option("--max", "-m", "max_apps", type=int, default=10, help="Max applications")
@click.option("--dry-run", is_flag=True, help="Search and analyze only, don't apply")
def run(platforms, query, location, max_apps, dry_run):
    """Run a batch job application session."""
    from main import CVBot

    async def _run():
        bot = CVBot()
        try:
            platform_list = list(platforms) if platforms else None

            if dry_run:
                console.print("[yellow]Dry run mode - will not submit applications[/yellow]\n")
                jobs = await bot.search_jobs(platform_list, query, location)
                if jobs:
                    await bot.analyze_jobs(jobs)
            else:
                await bot.run_batch(platform_list, max_apps, query, location)
        finally:
            await bot.close()

    asyncio.run(_run())


@cli.command()
@click.option(
    "--platforms",
    "-p",
    multiple=True,
    help="Platforms to search",
)
@click.option("--query", "-q", required=True, help="Job search query")
@click.option("--location", "-l", default="Remote", help="Location filter")
def search(platforms, query, location):
    """Search for jobs without applying."""
    from main import CVBot

    async def _search():
        bot = CVBot()
        try:
            platform_list = list(platforms) if platforms else None
            jobs = await bot.search_jobs(platform_list, query, location)

            if jobs:
                table = Table(title=f"Found {len(jobs)} Jobs")
                table.add_column("Title", style="cyan")
                table.add_column("Company", style="green")
                table.add_column("Location")
                table.add_column("Platform")
                table.add_column("Easy Apply")

                for job in jobs[:20]:
                    table.add_row(
                        job.title[:40],
                        job.company[:25],
                        job.location[:20],
                        job.platform,
                        "Yes" if job.easy_apply else "No",
                    )

                console.print(table)
        finally:
            await bot.close()

    asyncio.run(_search())


@cli.command()
@click.argument("job_description", type=click.File("r"))
def analyze(job_description):
    """Analyze a job description for visa eligibility."""
    from bouncer.visa_rules import create_bouncer

    content = job_description.read()
    bouncer = create_bouncer()

    job_data = {
        "title": "Unknown",
        "company": "Unknown",
        "location": "Unknown",
        "description": content,
    }

    decision = bouncer.check(job_data)

    console.print("\n[bold]Bouncer Analysis Result[/bold]")
    console.print(f"Eligible: {'[green]Yes[/green]' if decision.eligible else '[red]No[/red]'}")
    console.print(f"Confidence: {decision.confidence:.0%}")
    console.print(f"Method: {decision.method}")
    console.print(f"Reason: {decision.reason}")

    if decision.details.get("red_flags"):
        console.print("\n[red]Red Flags:[/red]")
        for flag in decision.details["red_flags"]:
            console.print(f"  - {flag}")

    if decision.details.get("positive_signals"):
        console.print("\n[green]Positive Signals:[/green]")
        for signal in decision.details["positive_signals"]:
            console.print(f"  - {signal}")


@cli.command()
@click.argument("job_description", type=click.File("r"))
@click.option("--variant", "-v", type=click.Choice(["standard", "short_pitch", "email"]), default="standard")
def cover_letter(job_description, variant):
    """Generate a cover letter for a job description."""
    from resume.latex_parser import parse_resume
    from cover_letter.generator import CoverLetterGenerator, CoverLetterVariant
    from core.llm_client import create_llm_client

    # Parse resume
    resume = parse_resume("data/resume_faangpath.tex")
    llm = create_llm_client()
    generator = CoverLetterGenerator(llm, resume.to_dict())

    content = job_description.read()
    job_data = {
        "title": "Software Engineer",
        "company": "Company",
        "description": content,
    }

    variant_enum = {
        "standard": CoverLetterVariant.STANDARD,
        "short_pitch": CoverLetterVariant.SHORT_PITCH,
        "email": CoverLetterVariant.EMAIL,
    }[variant]

    result = generator.generate(job_data, variant_enum)

    console.print(f"\n[bold]Generated Cover Letter ({variant})[/bold]")
    console.print(f"Word count: {result.word_count}\n")
    console.print(result.content)


@cli.command()
@click.option(
    "--platforms",
    "-p",
    multiple=True,
    default=["linkedin", "indeed", "bayt", "wellfound"],
    help="Platforms to search",
)
@click.option(
    "--queries",
    "-q",
    multiple=True,
    help="Job queries (default: from settings)",
)
@click.option("--location", "-l", default="Remote", help="Location filter")
@click.option("--max-concurrent", "-c", type=int, default=2, help="Max concurrent searches")
def parallel(platforms, queries, location, max_concurrent):
    """Search multiple platforms and queries in parallel."""
    from main import CVBot
    from config.settings import settings as app_settings

    async def _parallel():
        bot = CVBot()
        try:
            query_list = list(queries) if queries else app_settings.target_roles_list
            platform_list = list(platforms)

            console.print(f"[bold magenta]Parallel Search[/bold magenta]")
            console.print(f"Platforms: {', '.join(platform_list)}")
            console.print(f"Queries: {', '.join(query_list)}")
            console.print(f"Location: {location}")
            console.print(f"Max concurrent: {max_concurrent}\n")

            jobs = await bot.search_jobs_parallel(
                platforms=platform_list,
                queries=query_list,
                location=location,
                max_concurrent=max_concurrent,
            )

            if jobs:
                table = Table(title=f"Found {len(jobs)} Unique Jobs")
                table.add_column("#", style="dim", width=3)
                table.add_column("Title", style="cyan", max_width=35)
                table.add_column("Company", style="green", max_width=20)
                table.add_column("Location", style="yellow", max_width=15)
                table.add_column("Platform", style="blue", max_width=10)

                for i, job in enumerate(jobs[:30], 1):
                    table.add_row(
                        str(i),
                        job.title[:32] + "..." if len(job.title) > 35 else job.title,
                        job.company[:17] + "..." if len(job.company) > 20 else job.company,
                        job.location[:12] + "..." if len(job.location) > 15 else job.location,
                        job.platform,
                    )

                console.print(table)
                if len(jobs) > 30:
                    console.print(f"[dim]... and {len(jobs) - 30} more jobs[/dim]")
        finally:
            await bot.close()

    asyncio.run(_parallel())


@cli.command()
def stats():
    """Show application statistics."""
    from tracker.application_tracker import create_tracker

    tracker = create_tracker()
    stats = tracker.get_stats()

    table = Table(title="Application Statistics")
    table.add_column("Metric", style="cyan")
    table.add_column("Value", style="green")

    table.add_row("Total Jobs Discovered", str(stats["total_jobs_discovered"]))
    table.add_row("Applications Submitted", str(stats["applications_submitted"]))
    table.add_row("Interviews", str(stats["interviews"]))
    table.add_row("Offers", str(stats["offers"]))
    table.add_row("Success Rate", f"{stats['success_rate']:.1%}")

    console.print(table)

    # Today's stats
    today_apps = tracker.get_applications_today()
    from config.settings import settings
    remaining = settings.daily_application_limit - today_apps

    console.print(f"\nToday: {today_apps} applications submitted")
    console.print(f"Remaining: {remaining}")


@cli.command()
def parse_resume():
    """Parse and display resume information."""
    from resume.latex_parser import parse_resume as parse

    resume = parse("data/resume_faangpath.tex")

    console.print("[bold]Parsed Resume[/bold]\n")
    console.print(f"Name: {resume.name}")
    console.print(f"Email: {resume.email}")
    console.print(f"Phone: {resume.phone}")
    console.print(f"LinkedIn: {resume.linkedin}")

    console.print("\n[bold]Education:[/bold]")
    for edu in resume.education:
        console.print(f"  - {edu.degree} @ {edu.institution} ({edu.date_range})")
        if edu.gpa:
            console.print(f"    GPA: {edu.gpa}")

    console.print(f"\n[bold]Experience ({len(resume.experience)} entries):[/bold]")
    for exp in resume.experience[:5]:
        console.print(f"  - {exp.title}")
        console.print(f"    {exp.date_range}")

    console.print("\n[bold]Skills:[/bold]")
    for category, skills in resume.skills.items():
        console.print(f"  {category}: {', '.join(skills[:10])}")


@cli.command()
@click.option("--platform", "-p", required=True, help="Platform to login to")
def login(platform):
    """Login to a job platform (opens browser)."""
    from main import CVBot

    async def _login():
        bot = CVBot()
        try:
            plat = await bot._get_platform(platform)
            success = await plat.login()
            if success:
                console.print(f"[green]Successfully logged in to {platform}![/green]")
            else:
                console.print(f"[yellow]Login may be required. Browser opened for manual login.[/yellow]")

            # Keep browser open for user
            console.print("Press Enter to close browser...")
            input()
        finally:
            await bot.close()

    asyncio.run(_login())


@cli.command()
def test_llm():
    """Test the LLM connection."""
    from core.llm_client import create_llm_client

    console.print("Testing OpenRouter/DeepSeek connection...")

    try:
        llm = create_llm_client()
        response = llm.chat(
            messages=[{"role": "user", "content": "Say 'CV Bot connected!' in exactly 3 words."}],
            max_tokens=20,
        )
        console.print(f"[green]Success![/green] Response: {response}")
    except Exception as e:
        console.print(f"[red]Failed:[/red] {e}")


if __name__ == "__main__":
    cli()
