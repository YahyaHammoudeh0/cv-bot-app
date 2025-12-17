"""Indeed Apply automation using direct Playwright (best-effort).

This intentionally stops short of final submission; it focuses on:
- Opening the apply flow (Indeed Apply vs company site)
- Filling contact fields when present
- Uploading a resume PDF if provided
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional

from playwright.async_api import BrowserContext, Page, async_playwright

logger = logging.getLogger(__name__)

from utils.browser_profile import get_profile_dir

PROFILE_DIR = get_profile_dir("indeed").absolute()


@dataclass
class IndeedApplyResult:
    success: bool
    flow: str  # "indeed_apply" | "company_site" | "unknown"
    final_url: str
    error: Optional[str] = None


class IndeedApplyBot:
    def __init__(self, headless: bool = False):
        self.headless = headless
        self.context: Optional[BrowserContext] = None
        self.page: Optional[Page] = None
        self._playwright = None

    async def start(self):
        PROFILE_DIR.mkdir(parents=True, exist_ok=True)
        self._playwright = await async_playwright().start()
        self.context = await self._playwright.chromium.launch_persistent_context(
            user_data_dir=str(PROFILE_DIR),
            headless=self.headless,
            viewport={"width": 1280, "height": 900},
            channel="chrome",
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-default-browser-check",
                "--disable-dev-shm-usage",
            ],
        )
        self.page = self.context.pages[0] if self.context.pages else await self.context.new_page()
        await self.page.add_init_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"
        )

    async def stop(self):
        if self.context:
            await self.context.close()
        if self._playwright:
            await self._playwright.stop()

    async def _human_delay(self, min_ms: int = 400, max_ms: int = 900):
        import random

        await asyncio.sleep(random.randint(min_ms, max_ms) / 1000)

    async def _click_first(self, selectors: list[str], timeout_ms: int = 2000) -> bool:
        if not self.page:
            return False
        for sel in selectors:
            try:
                el = await self.page.query_selector(sel)
                if el:
                    await el.click(timeout=timeout_ms)
                    return True
            except Exception:
                continue
        return False

    async def _fill_if_present(self, selectors: list[str], value: str):
        if not self.page or not value:
            return
        for sel in selectors:
            try:
                el = await self.page.query_selector(sel)
                if el:
                    await el.fill(value)
                    return
            except Exception:
                continue

    async def _upload_resume_if_possible(self, resume_pdf_path: Optional[str]) -> bool:
        if not self.page or not resume_pdf_path:
            return False
        path = Path(resume_pdf_path)
        if not path.exists():
            return False

        # Try to reveal the upload control if resume selection list is shown.
        await self._click_first(
            [
                'button:has-text("Upload resume")',
                'button:has-text("Upload a resume")',
                'button:has-text("Upload")',
                'a:has-text("Upload resume")',
                'label:has-text("Upload resume")',
            ],
            timeout_ms=1500,
        )

        # Prefer explicit file inputs.
        file_inputs = await self.page.query_selector_all('input[type="file"]')
        for inp in file_inputs:
            try:
                await inp.set_input_files(str(path))
                await self._human_delay()
                return True
            except Exception:
                continue

        return False

    async def _detect_flow(self) -> str:
        if not self.page:
            return "unknown"
        url = (self.page.url or "").lower()
        if "smartapply" in url or "indeedapply" in url or "/beta/indeedapply" in url:
            return "indeed_apply"
        return "unknown"

    async def open_apply(
        self,
        job_url: str,
        applicant: Optional[Dict[str, Any]] = None,
        resume_pdf_path: Optional[str] = None,
    ) -> IndeedApplyResult:
        """
        Open Indeed apply flow for a given job.

        If the job uses "Apply on company site", this returns flow="company_site".
        """
        if not self.page:
            raise RuntimeError("Bot not started")

        applicant = applicant or {}

        try:
            await self.page.goto(job_url, wait_until="domcontentloaded")
            await self._human_delay()

            # If this is a company-site apply, don't attempt automation.
            page_text = (await self.page.content()).lower()
            if "apply on company site" in page_text:
                # Best-effort click so the user lands in the company site tab.
                await self._click_first(
                    [
                        'a:has-text("Apply on company site")',
                        'button:has-text("Apply on company site")',
                        '[aria-label*="Apply on company site"]',
                    ]
                )
                return IndeedApplyResult(success=True, flow="company_site", final_url=self.page.url)

            # Start apply.
            clicked = await self._click_first(
                [
                    'button:has-text("Apply now")',
                    'button:has-text("Easily apply")',
                    'a:has-text("Apply now")',
                    'a:has-text("Easily apply")',
                    '#indeedApplyButton',
                ],
                timeout_ms=3000,
            )
            if not clicked:
                return IndeedApplyResult(success=False, flow="unknown", final_url=self.page.url, error="Apply button not found")

            # Wait for either navigation or smart-apply modules to load.
            try:
                await self.page.wait_for_load_state("domcontentloaded", timeout=15000)
            except Exception:
                pass
            await self._human_delay()

            # Fill contact fields when present (best-effort).
            await self._fill_if_present(
                ['input[name="firstName"]', 'input[autocomplete="given-name"]', 'input[aria-label*="First name"]'],
                str(applicant.get("first_name") or applicant.get("name", "")).split(" ")[0] if applicant.get("name") else str(applicant.get("first_name", "")),
            )
            await self._fill_if_present(
                ['input[name="lastName"]', 'input[autocomplete="family-name"]', 'input[aria-label*="Last name"]'],
                " ".join(str(applicant.get("name", "")).split(" ")[1:]) if applicant.get("name") else str(applicant.get("last_name", "")),
            )
            await self._fill_if_present(
                ['input[type="email"]', 'input[name="email"]', 'input[autocomplete="email"]'],
                str(applicant.get("email", "")),
            )
            await self._fill_if_present(
                ['input[type="tel"]', 'input[name="phoneNumber"]', 'input[autocomplete="tel"]'],
                str(applicant.get("phone", "")),
            )

            # Resume upload/selection step.
            await self._upload_resume_if_possible(resume_pdf_path)

            # Don't submit. Just leave the user at the current step.
            return IndeedApplyResult(success=True, flow=await self._detect_flow(), final_url=self.page.url)

        except Exception as exc:
            logger.warning(f"[Indeed Apply] Failed: {exc}")
            return IndeedApplyResult(success=False, flow="unknown", final_url=getattr(self.page, "url", job_url), error=str(exc))


async def open_indeed_apply(
    job_url: str,
    applicant: Optional[Dict[str, Any]] = None,
    resume_pdf_path: Optional[str] = None,
    headless: bool = False,
) -> IndeedApplyResult:
    bot = IndeedApplyBot(headless=headless)
    await bot.start()
    try:
        return await bot.open_apply(job_url, applicant=applicant, resume_pdf_path=resume_pdf_path)
    finally:
        await bot.stop()
