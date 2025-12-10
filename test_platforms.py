"""Test script to verify each platform adapter works correctly."""

import asyncio
from rich.console import Console
from rich.table import Table

from config.settings import settings
from core.browser_agent import create_browser_agent
from config.platforms import get_platform_config
from platforms.linkedin import LinkedInPlatform
from platforms.indeed import IndeedPlatform
from platforms.glassdoor import GlassdoorPlatform
from platforms.wellfound import WellfoundPlatform
from platforms.ziprecruiter import ZipRecruiterPlatform
from platforms.bayt import BaytPlatform

console = Console()

PLATFORM_CLASSES = {
    "linkedin": LinkedInPlatform,
    "indeed": IndeedPlatform,
    "glassdoor": GlassdoorPlatform,
    "wellfound": WellfoundPlatform,
    "ziprecruiter": ZipRecruiterPlatform,
    "bayt": BaytPlatform,
}


async def test_platform(platform_name: str, browser_agent, query: str = "Software Engineer", location: str = "Remote"):
    """Test a single platform's search functionality."""
    console.print(f"\n[bold blue]{'='*60}[/bold blue]")
    console.print(f"[bold blue]Testing: {platform_name.upper()}[/bold blue]")
    console.print(f"[bold blue]{'='*60}[/bold blue]")

    try:
        config = get_platform_config(platform_name)
        platform_class = PLATFORM_CLASSES[platform_name]
        platform = platform_class(browser_agent, config.__dict__)

        console.print(f"[cyan]Searching for: {query} in {location}[/cyan]")

        jobs = await platform.search_jobs(query, location, {})

        if jobs:
            console.print(f"[green]✓ SUCCESS: Found {len(jobs)} jobs[/green]")

            # Show first 3 jobs as sample
            table = Table(title=f"{platform_name.title()} Sample Jobs (first 3)")
            table.add_column("Title", style="cyan", max_width=30)
            table.add_column("Company", style="green", max_width=20)
            table.add_column("Location", style="yellow", max_width=20)
            table.add_column("URL", style="blue", max_width=40)

            for job in jobs[:3]:
                table.add_row(
                    job.title[:30] if job.title else "N/A",
                    job.company[:20] if job.company else "N/A",
                    job.location[:20] if job.location else "N/A",
                    job.url[:40] if job.url else "N/A"
                )

            console.print(table)
            return {"platform": platform_name, "status": "success", "jobs_found": len(jobs), "sample": jobs[:3]}
        else:
            console.print(f"[yellow]⚠ WARNING: Search completed but 0 jobs returned[/yellow]")
            return {"platform": platform_name, "status": "no_jobs", "jobs_found": 0, "sample": []}

    except Exception as e:
        console.print(f"[red]✗ FAILED: {str(e)[:100]}[/red]")
        return {"platform": platform_name, "status": "error", "error": str(e), "jobs_found": 0}


async def test_single_platform(platform_name: str):
    """Test a single platform."""
    browser_agent = create_browser_agent()

    try:
        result = await test_platform(platform_name, browser_agent)
        return result
    finally:
        await browser_agent.close()


async def test_all_platforms_sequential():
    """Test all platforms one by one."""
    console.print("[bold magenta]Starting Sequential Platform Tests[/bold magenta]")
    console.print(f"Platforms to test: {', '.join(PLATFORM_CLASSES.keys())}\n")

    browser_agent = create_browser_agent()
    results = []

    try:
        for platform_name in PLATFORM_CLASSES.keys():
            result = await test_platform(platform_name, browser_agent)
            results.append(result)

            # Small delay between platforms
            await asyncio.sleep(2)
    finally:
        await browser_agent.close()

    # Print summary
    console.print("\n[bold magenta]=" * 60)
    console.print("[bold magenta]TEST SUMMARY[/bold magenta]")
    console.print("[bold magenta]=" * 60)

    summary_table = Table(title="Platform Test Results")
    summary_table.add_column("Platform", style="cyan")
    summary_table.add_column("Status", style="green")
    summary_table.add_column("Jobs Found", style="yellow")

    for result in results:
        status_color = "green" if result["status"] == "success" else "yellow" if result["status"] == "no_jobs" else "red"
        summary_table.add_row(
            result["platform"],
            f"[{status_color}]{result['status']}[/{status_color}]",
            str(result.get("jobs_found", 0))
        )

    console.print(summary_table)
    return results


if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1:
        # Test specific platform
        platform = sys.argv[1].lower()
        if platform in PLATFORM_CLASSES:
            asyncio.run(test_single_platform(platform))
        else:
            console.print(f"[red]Unknown platform: {platform}[/red]")
            console.print(f"Available: {', '.join(PLATFORM_CLASSES.keys())}")
    else:
        # Test all platforms
        asyncio.run(test_all_platforms_sequential())
