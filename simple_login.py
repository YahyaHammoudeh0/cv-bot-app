"""Simple login script using Playwright directly."""

import asyncio
from pathlib import Path
from playwright.async_api import async_playwright

from utils.browser_profile import get_profile_dir

PLATFORM_URLS = {
    "linkedin": "https://www.linkedin.com/login",
    "indeed": "https://secure.indeed.com/account/login",
    "glassdoor": "https://www.glassdoor.com/profile/login_input.htm",
    "wellfound": "https://wellfound.com/login",
    "ziprecruiter": "https://www.ziprecruiter.com/login",
    "bayt": "https://www.bayt.com/en/login/",
}


async def login_to_platform(platform: str):
    """Open browser for manual login."""
    if platform not in PLATFORM_URLS:
        print(f"Unknown platform: {platform}")
        print(f"Available: {', '.join(PLATFORM_URLS.keys())}")
        return

    profile_dir = get_profile_dir(platform).absolute()

    print(f"\n=== Logging into {platform.upper()} ===")
    print(f"Browser profile: {profile_dir}")

    # Ensure profile directory exists
    profile_dir.mkdir(parents=True, exist_ok=True)

    async with async_playwright() as p:
        # Launch persistent browser context using system Chrome
        context = await p.chromium.launch_persistent_context(
            user_data_dir=str(profile_dir),
            headless=False,
            viewport={"width": 1280, "height": 800},
            channel="chrome",  # Use system Google Chrome
        )

        page = context.pages[0] if context.pages else await context.new_page()

        # Navigate to login page
        await page.goto(PLATFORM_URLS[platform])

        print(f"\nBrowser opened to {platform} login page.")
        print("Please log in manually.")
        print("Once logged in, the session will be saved automatically.")
        print("\n>>> You have 120 seconds to log in <<<")

        # Wait for user to login (countdown)
        for remaining in range(120, 0, -10):
            print(f"  {remaining} seconds remaining...")
            await asyncio.sleep(10)

        print(f"Session saved for {platform}!")

        await context.close()


async def check_login(platform: str):
    """Check if logged into a platform."""
    print(f"\n=== Checking {platform.upper()} login status ===")
    profile_dir = get_profile_dir(platform).absolute()

    async with async_playwright() as p:
        context = await p.chromium.launch_persistent_context(
            user_data_dir=str(profile_dir),
            headless=False,
            viewport={"width": 1280, "height": 800},
            channel="chrome",  # Use system Google Chrome
        )

        page = context.pages[0] if context.pages else await context.new_page()

        # Navigate to main site
        if platform == "linkedin":
            await page.goto("https://www.linkedin.com/feed/")
        elif platform == "indeed":
            await page.goto("https://www.indeed.com/")

        await asyncio.sleep(3)

        current_url = page.url
        print(f"Current URL: {current_url}")

        if "login" in current_url.lower() or "signin" in current_url.lower():
            print(f"NOT logged in to {platform}")
        else:
            print(f"LOGGED IN to {platform}!")

        print("\n>>> Press ENTER to close <<<")
        await asyncio.get_event_loop().run_in_executor(None, input)

        await context.close()


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Usage:")
        print("  python simple_login.py linkedin       - Login to LinkedIn")
        print("  python simple_login.py check linkedin - Check LinkedIn login")
        print(f"\nAvailable platforms: {', '.join(PLATFORM_URLS.keys())}")
    elif sys.argv[1] == "check" and len(sys.argv) > 2:
        asyncio.run(check_login(sys.argv[2]))
    else:
        asyncio.run(login_to_platform(sys.argv[1]))
