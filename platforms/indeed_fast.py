"""Fast Indeed scraper using direct Playwright (no LLM navigation)."""

import asyncio
import logging
import re
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode

from playwright.async_api import BrowserContext, Page, async_playwright

logger = logging.getLogger(__name__)

from utils.browser_profile import get_profile_dir

# Dedicated profile for Indeed reduces Cloudflare re-challenges.
PROFILE_DIR = get_profile_dir("indeed").absolute()


class IndeedFastScraper:
    """Fast Indeed job scraper using two-pane layout when available."""

    def __init__(self, headless: bool = False, base_url: str = "https://www.indeed.com"):
        self.headless = headless
        self.base_url = base_url.rstrip("/")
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
        logger.info("[Indeed Fast] Browser started with persistent profile")

    async def stop(self):
        if self.context:
            await self.context.close()
        if self._playwright:
            await self._playwright.stop()
        logger.info("[Indeed Fast] Browser closed")

    async def _human_delay(self, min_ms: int = 700, max_ms: int = 1600):
        import random

        await asyncio.sleep(random.randint(min_ms, max_ms) / 1000)

    async def _best_effort_close_popups(self):
        if not self.page:
            return
        selectors = [
            'button:has-text("Accept")',
            'button:has-text("I agree")',
            'button[aria-label="Close"]',
            '[aria-label="Close"][role="button"]',
            'button:has-text("Close")',
            'button:has-text("No thanks")',
        ]
        for sel in selectors:
            try:
                el = await self.page.query_selector(sel)
                if el:
                    await el.click(timeout=750)
                    await self._human_delay(200, 450)
            except Exception:
                continue

    def _make_search_url(self, query: str, location: str, start: int = 0) -> str:
        params = {
            "q": query,
            "l": location,
        }
        if start:
            params["start"] = str(start)
        return f"{self.base_url}/jobs?{urlencode(params)}"

    async def _extract_cards(self) -> List[Dict[str, Any]]:
        """Extract job cards from the left panel."""
        if not self.page:
            return []
        js = r"""() => {
            const jobs = [];
            const cards = document.querySelectorAll('.job_seen_beacon');
            for (const card of cards) {
                const link = card.querySelector('a[data-jk][href]');
                if (!link) continue;
                const jk = link.getAttribute('data-jk') || '';
                if (!jk) continue;

                const titleEl = card.querySelector('#jobTitle-' + jk) || card.querySelector('h2.jobTitle span[title]');
                const title = (titleEl?.textContent || '').trim();

                const companyEl = card.querySelector('[data-testid="company-name"]');
                const company = (companyEl?.textContent || '').trim();

                const locationEl = card.querySelector('[data-testid="text-location"]');
                const location = (locationEl?.textContent || '').trim();

                const easyApply = !!card.querySelector('.iaIcon, .easily-apply-badge') ||
                    (card.innerText || '').toLowerCase().includes('easily apply');

                jobs.push({
                    id: jk,
                    title,
                    company,
                    location,
                    url: link.href,
                    easy_apply: easyApply,
                });
            }
            return jobs;
        }"""
        try:
            return await self.page.evaluate(js)
        except Exception as exc:
            logger.warning(f"[Indeed Fast] Failed to extract cards: {exc}")
            return []

    async def _wait_for_job_details(self):
        """Wait until the right panel has a job description."""
        if not self.page:
            return
        await self.page.wait_for_selector("#jobDescriptionText, [data-testid=\"jobsearch-JobDescriptionText\"]", timeout=15000)

    async def _extract_open_job_details(self) -> Dict[str, Any]:
        """Extract details from the right panel for the currently-open job."""
        if not self.page:
            return {}

        js = r"""() => {
            const titleEl = document.querySelector('[data-testid="jobsearch-JobInfoHeader-title"]')
                || document.querySelector('h1')
                || document.querySelector('h2.jobsearch-JobInfoHeader-title');
            const title = (titleEl?.innerText || titleEl?.textContent || '').replace(/\s+-\s+job post\s*$/i, '').trim();

            const companyEl =
                document.querySelector('[data-testid="inlineHeader-companyName"]')
                || document.querySelector('[data-testid="jobsearch-CompanyInfoContainer"] [data-company-name="true"]')
                || document.querySelector('[data-testid="jobsearch-CompanyInfoContainer"] a');
            const company = (companyEl?.innerText || companyEl?.textContent || '').trim();

            const locationEl =
                document.querySelector('[data-testid="jobsearch-JobInfoHeader-companyLocation"]')
                || document.querySelector('[data-testid="inlineHeader-companyLocation"]')
                || document.querySelector('#jobLocationText');
            const location = (locationEl?.innerText || locationEl?.textContent || '').trim();

            const descEl = document.querySelector('#jobDescriptionText')
                || document.querySelector('[data-testid="jobsearch-JobDescriptionText"]');
            const description = (descEl?.innerText || descEl?.textContent || '').trim();

            const text = (document.querySelector('#jobsearch-ViewJobButtons-container')?.innerText || document.body.innerText || '').toLowerCase();
            const easyApply = text.includes('easily apply') || text.includes('indeed apply');

            return { title, company, location, description, easy_apply: easyApply };
        }"""
        try:
            return await self.page.evaluate(js)
        except Exception as exc:
            logger.warning(f"[Indeed Fast] Failed to extract job details: {exc}")
            return {}

    async def search_jobs(
        self,
        query: str,
        location: str,
        max_jobs: int = 50,
        max_pages: int = 3,
        get_details: bool = True,
    ) -> List[Dict[str, Any]]:
        """
        Search jobs on Indeed.

        Returns list of dicts with keys: id, title, company, location, url, description, easy_apply.
        """
        if not self.page:
            raise RuntimeError("Scraper not started")

        collected: List[Dict[str, Any]] = []
        seen_keys: set[str] = set()

        for page_idx in range(max_pages):
            start = page_idx * 10
            url = self._make_search_url(query, location, start=start)
            logger.info(f"[Indeed Fast] Navigating to: {url}")
            await self.page.goto(url, wait_until="domcontentloaded")
            await self._human_delay()
            await self._best_effort_close_popups()

            await self.page.wait_for_selector(".job_seen_beacon a[data-jk]", timeout=15000)

            # Scroll a bit to ensure more cards render
            for _ in range(4):
                await self.page.mouse.wheel(0, 800)
                await self._human_delay(250, 550)

            cards = await self._extract_cards()
            if not cards:
                continue

            for card in cards:
                jk = card.get("id", "")
                if not jk:
                    continue

                unique_key = f"indeed_{jk}"
                if unique_key in seen_keys:
                    continue
                seen_keys.add(unique_key)

                job: Dict[str, Any] = {
                    "platform": "indeed",
                    "id": unique_key,
                    "title": card.get("title", ""),
                    "company": card.get("company", ""),
                    "location": card.get("location", ""),
                    "url": card.get("url", ""),
                    "easy_apply": bool(card.get("easy_apply", False)),
                    "description": "",
                }

                if get_details:
                    try:
                        # Try clicking the job card to open the right panel.
                        link_sel = f'a[data-jk="{jk}"]'
                        link = await self.page.query_selector(link_sel)
                        if link:
                            await link.click()
                            await self._human_delay(400, 800)
                            await self._wait_for_job_details()
                            details = await self._extract_open_job_details()
                            if details.get("description"):
                                job["description"] = details.get("description", "")[:8000]
                            job["title"] = details.get("title") or job["title"]
                            job["company"] = details.get("company") or job["company"]
                            job["location"] = details.get("location") or job["location"]
                            job["easy_apply"] = bool(details.get("easy_apply", job["easy_apply"]))
                    except Exception as exc:
                        logger.debug(f"[Indeed Fast] Detail extraction failed for {jk}: {exc}")

                collected.append(job)
                if len(collected) >= max_jobs:
                    return collected

            await self._human_delay(800, 1400)

        return collected
