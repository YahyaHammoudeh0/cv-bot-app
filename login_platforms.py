"""Login to job platforms - run this once to save your sessions."""

import asyncio
from pathlib import Path
from rich.console import Console
from rich.prompt import Prompt

from browser_use import Browser
from browser_use.browser.profile import BrowserProfile

console = Console()

# Persistent browser profile path
PROFILE_DIR = Path("./data/browser_profile").absolute()

PLATFORM_URLS = {
    "linkedin": "https://www.linkedin.com/login",
    "indeed": "https://secure.indeed.com/account/login",
    "glassdoor": "https://www.glassdoor.com/profile/login_input.htm",
    "wellfound": "https://wellfound.com/login",
    "ziprecruiter": "https://www.ziprecruiter.com/login",
    "bayt": "https://www.bayt.com/en/login/",
}


async def login_to_platform(platform: str, wait_for_input: bool = True):
    """Open browser for manual login to a platform."""
    if platform not in PLATFORM_URLS:
        console.print(f"[red]Unknown platform: {platform}[/red]")
        console.print(f"Available: {', '.join(PLATFORM_URLS.keys())}")
        return

    console.print(f"\n[bold blue]Logging into {platform.upper()}[/bold blue]")
    console.print(f"Browser profile: {PROFILE_DIR}")

    # Ensure profile directory exists
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)

    # Create browser with persistent profile
    profile = BrowserProfile(
        headless=False,
        user_data_dir=str(PROFILE_DIR),
        channel="chrome",  # Use system Google Chrome for stability
    )

    browser = Browser(browser_profile=profile)

    try:
        await browser.start()

        # Navigate to login page
        await browser.navigate_to(PLATFORM_URLS[platform])

        console.print(f"\n[yellow]Browser opened to {platform} login page.[/yellow]")
        console.print("[yellow]Please log in manually.[/yellow]")
        console.print("[yellow]Once logged in, the session will be saved to your browser profile.[/yellow]")

        if wait_for_input:
            # Wait for user to press Enter
            console.print("\n[bold cyan]Press ENTER when you're done logging in...[/bold cyan]")
            await asyncio.get_event_loop().run_in_executor(None, input)
        else:
            # Fallback to timer
            console.print("\n[cyan]You have 120 seconds to log in...[/cyan]")
            for i in range(120, 0, -10):
                console.print(f"[dim]{i} seconds remaining...[/dim]")
                await asyncio.sleep(10)

        console.print(f"[green]Session saved for {platform}![/green]")

    finally:
        await browser.stop()


async def login_all():
    """Login to all platforms sequentially."""
    for platform in PLATFORM_URLS.keys():
        response = Prompt.ask(
            f"\nLogin to {platform}?",
            choices=["y", "n", "skip"],
            default="y"
        )

        if response == "y":
            await login_to_platform(platform)
        elif response == "skip":
            console.print("[yellow]Skipping remaining platforms.[/yellow]")
            break


async def check_logins():
    """Check which platforms you're logged into."""
    console.print("\n[bold blue]Checking login status for all platforms...[/bold blue]")

    # Create browser with persistent profile
    profile = BrowserProfile(
        headless=False,
        user_data_dir=str(PROFILE_DIR),
        channel="chrome",  # Use system Google Chrome for stability
    )

    browser = Browser(browser_profile=profile)

    try:
        await browser.start()

        for platform, login_url in PLATFORM_URLS.items():
            # Navigate to each platform's main page
            main_url = login_url.split('/login')[0].split('/account')[0].split('/profile')[0]
            if 'secure.indeed' in main_url:
                main_url = "https://www.indeed.com"

            try:
                await browser.navigate_to(main_url)
                await asyncio.sleep(2)

                # Check URL - if redirected to login, not logged in
                current_url = await browser.get_current_page_url()
                if 'login' in current_url.lower() or 'signin' in current_url.lower() or 'auth' in current_url.lower():
                    console.print(f"[red]✗ {platform}: Not logged in[/red]")
                else:
                    console.print(f"[green]✓ {platform}: Logged in[/green]")
            except Exception as e:
                console.print(f"[yellow]? {platform}: Could not check ({str(e)[:30]})[/yellow]")

    finally:
        await browser.stop()


if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1:
        arg = sys.argv[1].lower()
        if arg == "check":
            asyncio.run(check_logins())
        elif arg == "all":
            asyncio.run(login_all())
        elif arg in PLATFORM_URLS:
            asyncio.run(login_to_platform(arg))
        else:
            console.print(f"[red]Unknown command: {arg}[/red]")
            console.print("Usage:")
            console.print("  python login_platforms.py linkedin  - Login to LinkedIn")
            console.print("  python login_platforms.py all       - Login to all platforms")
            console.print("  python login_platforms.py check     - Check login status")
    else:
        console.print("[bold]Platform Login Helper[/bold]")
        console.print("\nUsage:")
        console.print("  python login_platforms.py <platform>  - Login to a specific platform")
        console.print("  python login_platforms.py all         - Login to all platforms")
        console.print("  python login_platforms.py check       - Check login status")
        console.print(f"\nAvailable platforms: {', '.join(PLATFORM_URLS.keys())}")
