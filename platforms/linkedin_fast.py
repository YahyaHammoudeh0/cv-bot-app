"""Fast LinkedIn scraper using direct Playwright - no LLM for navigation."""

import asyncio
import logging
import re
from typing import List, Dict, Any, Optional
from pathlib import Path

from playwright.async_api import async_playwright, Page, BrowserContext

logger = logging.getLogger(__name__)

from utils.browser_profile import get_profile_dir

# Browser profile for session persistence
PROFILE_DIR = get_profile_dir("linkedin").absolute()


class LinkedInFastScraper:
    """Fast LinkedIn job scraper using direct Playwright commands."""

    def __init__(self, headless: bool = False):
        self.headless = headless
        self.context: Optional[BrowserContext] = None
        self.page: Optional[Page] = None
        self._playwright = None

    async def start(self):
        """Start browser with persistent profile."""
        PROFILE_DIR.mkdir(parents=True, exist_ok=True)

        self._playwright = await async_playwright().start()
        self.context = await self._playwright.chromium.launch_persistent_context(
            user_data_dir=str(PROFILE_DIR),
            headless=self.headless,
            viewport={"width": 1280, "height": 900},
            channel="chrome",  # Use system Chrome
        )
        self.page = self.context.pages[0] if self.context.pages else await self.context.new_page()
        logger.info("[LinkedIn Fast] Browser started with persistent profile")

    async def stop(self):
        """Close browser."""
        if self.context:
            await self.context.close()
        if self._playwright:
            await self._playwright.stop()
        logger.info("[LinkedIn Fast] Browser closed")

    async def _human_delay(self, min_ms: int = 800, max_ms: int = 2000):
        """Random human-like delay."""
        import random
        delay = random.randint(min_ms, max_ms) / 1000
        await asyncio.sleep(delay)

    async def _scroll_job_list_until_loaded(self, target_count: int = 25, already_seen: set = None) -> int:
        """Scroll within the job list panel until target jobs are loaded or no more appear."""
        already_seen = already_seen or set()
        last_count = 0
        stale_rounds = 0

        for attempt in range(40):  # Max 40 scroll attempts for more jobs
            # Count current jobs using multiple selectors
            current_count = await self.page.evaluate("""() => {
                const ids = new Set();
                // Method 1: data-view-name job cards (newer LinkedIn)
                document.querySelectorAll('[data-view-name="job-card"]').forEach(card => {
                    const link = card.querySelector('a[href*="/jobs/view/"]');
                    if (link) {
                        const match = link.href.match(/jobs\\/view\\/(\\d+)/);
                        if (match) ids.add(match[1]);
                    }
                });
                // Method 2: class-based job cards
                document.querySelectorAll('div[class*="job-card"], li[class*="job"]').forEach(card => {
                    const link = card.querySelector('a[href*="/jobs/view/"]');
                    if (link) {
                        const match = link.href.match(/jobs\\/view\\/(\\d+)/);
                        if (match) ids.add(match[1]);
                    }
                });
                // Method 3: Any link to job view
                document.querySelectorAll('a[href*="/jobs/view/"]').forEach(link => {
                    const match = link.href.match(/jobs\\/view\\/(\\d+)/);
                    if (match) ids.add(match[1]);
                });
                return ids.size;
            }""")

            if current_count >= target_count:
                return current_count

            if current_count == last_count:
                stale_rounds += 1
                if stale_rounds >= 4:  # No new jobs after 4 scrolls
                    return current_count
            else:
                stale_rounds = 0
                last_count = current_count

            # Scroll the job list container - try multiple strategies
            await self.page.evaluate("""() => {
                // Strategy 1: Find LazyColumn container (newer LinkedIn)
                const lazyCol = document.querySelector('[data-component-type="LazyColumn"]');
                if (lazyCol) {
                    const scrollable = lazyCol.closest('[style*="overflow"]') || lazyCol.parentElement;
                    if (scrollable) {
                        scrollable.scrollBy(0, 600);
                        return 'scrolled LazyColumn parent';
                    }
                }

                // Strategy 2: Find the left panel in two-pane layout
                const leftPanel = document.querySelector('.jobs-search-results-list, .scaffold-layout__list-container');
                if (leftPanel && leftPanel.scrollHeight > leftPanel.clientHeight) {
                    leftPanel.scrollBy(0, 600);
                    return 'scrolled left panel';
                }

                // Strategy 3: Find any scrollable div containing job cards
                const jobCard = document.querySelector('[data-view-name="job-card"], a[href*="/jobs/view/"]');
                if (jobCard) {
                    let el = jobCard.parentElement;
                    for (let i = 0; i < 10; i++) {
                        if (el && el.scrollHeight > el.clientHeight + 100) {
                            el.scrollBy(0, 600);
                            return 'scrolled job container';
                        }
                        el = el?.parentElement;
                    }
                }

                // Strategy 4: Scroll the main element
                const main = document.querySelector('main');
                if (main) {
                    main.scrollBy(0, 600);
                    return 'scrolled main';
                }

                // Fallback: scroll window
                window.scrollBy(0, 600);
                return 'scrolled window';
            }""")

            await self._human_delay(500, 800)

        return last_count

    async def _extract_jobs_from_list(self) -> List[Dict[str, Any]]:
        """Extract job data from the current list view."""
        js_extract = """
        (function() {
            const jobs = [];
            const seen = new Set();

            // Method 1: Job card divs (search results page)
            document.querySelectorAll('div[class*="job-card"], li[class*="job"]').forEach(card => {
                const link = card.querySelector('a[href*="/jobs/view/"]');
                if (!link) return;

                const href = link.href;
                const jobIdMatch = href.match(/jobs\\/view\\/(\\d+)/);
                const jobId = jobIdMatch ? jobIdMatch[1] : '';

                if (!jobId || seen.has(jobId)) return;
                seen.add(jobId);

                // Get text content - title is usually in the link or first strong text
                const titleEl = card.querySelector('a[href*="/jobs/view/"] strong, a[href*="/jobs/view/"]');
                const title = titleEl ? titleEl.textContent.trim() : '';

                // Company and location often in specific elements
                const companyEl = card.querySelector('[class*="company"], [class*="subtitle"], .artdeco-entity-lockup__subtitle');
                const company = companyEl ? companyEl.textContent.trim() : '';

                const locationEl = card.querySelector('[class*="location"], [class*="caption"], .artdeco-entity-lockup__caption');
                const location = locationEl ? locationEl.textContent.trim() : '';

                // Fallback: parse from innerText
                let finalTitle = title, finalCompany = company, finalLocation = location;
                if (!finalTitle || !finalCompany) {
                    const lines = card.innerText.split('\\n').map(s => s.trim()).filter(s => s.length > 2 && s.length < 100);
                    if (!finalTitle && lines[0]) finalTitle = lines[0];
                    if (!finalCompany && lines[1]) finalCompany = lines[1];
                    if (!finalLocation && lines[2]) finalLocation = lines[2];
                }

                if (finalTitle) {
                    // Clean up duplicate text in titles (LinkedIn sometimes has "TitleTitle")
                    let cleanTitle = finalTitle;
                    if (cleanTitle.length > 10) {
                        const half = Math.floor(cleanTitle.length / 2);
                        if (cleanTitle.substring(0, half) === cleanTitle.substring(half, half * 2)) {
                            cleanTitle = cleanTitle.substring(0, half);
                        }
                    }
                    // Remove "with verification" suffix
                    cleanTitle = cleanTitle.replace(/\\s*with verification$/i, '').trim();

                    jobs.push({
                        id: jobId,
                        title: cleanTitle.substring(0, 100),
                        company: finalCompany.substring(0, 100),
                        location: finalLocation.substring(0, 100),
                        url: 'https://www.linkedin.com/jobs/view/' + jobId,
                        easy_apply: card.innerText.includes('Easy Apply'),
                    });
                }
            });

            // Method 2: Direct links if no cards found
            if (jobs.length === 0) {
                document.querySelectorAll('a[href*="/jobs/view/"]').forEach(link => {
                    const href = link.href;
                    const jobIdMatch = href.match(/jobs\\/view\\/(\\d+)/);
                    const jobId = jobIdMatch ? jobIdMatch[1] : '';

                    if (!jobId || seen.has(jobId)) return;
                    seen.add(jobId);

                    const title = link.textContent.trim() || 'Job';
                    const parent = link.closest('li, div[class*="card"]');
                    const company = parent?.querySelector('[class*="company"]')?.textContent?.trim() || '';
                    const location = parent?.querySelector('[class*="location"]')?.textContent?.trim() || '';

                    jobs.push({
                        id: jobId,
                        title: title.substring(0, 100),
                        company: company.substring(0, 100),
                        location: location.substring(0, 100),
                        url: 'https://www.linkedin.com/jobs/view/' + jobId,
                        easy_apply: false,
                    });
                });
            }

            return jobs;
        })()
        """
        return await self.page.evaluate(js_extract)

    async def _extract_job_details(self) -> Dict[str, Any]:
        """Extract full job details from the detail panel or page."""
        js_details = """
        (function() {
            // Job detail panel or full page
            const descEl = document.querySelector('.jobs-description, [class*="job-details"], [class*="description"]');
            const description = descEl ? descEl.innerText : '';

            // Look for specific fields
            const getText = (selectors) => {
                for (const sel of selectors) {
                    const el = document.querySelector(sel);
                    if (el) return el.innerText.trim();
                }
                return '';
            };

            return {
                description: description.substring(0, 5000),
                requirements: '', // Usually in description
                salary: getText(['[class*="salary"]', '[class*="compensation"]']),
                employment_type: getText(['[class*="employment-type"]']),
                seniority: getText(['[class*="seniority"]', '[class*="experience-level"]']),
            };
        })()
        """
        return await self.page.evaluate(js_details)

    async def _click_job_card(self, job_id: str) -> bool:
        """Click a job card in the left panel to show details in right panel."""
        try:
            # Find and click the job card with this ID
            clicked = await self.page.evaluate(f"""(jobId) => {{
                const cards = document.querySelectorAll('div[class*="job-card"], li[class*="job"]');
                for (const card of cards) {{
                    const link = card.querySelector('a[href*="/jobs/view/"]');
                    if (link && link.href.includes(jobId)) {{
                        card.click();
                        return true;
                    }}
                }}
                return false;
            }}""", job_id)
            return clicked
        except Exception:
            return False

    async def _extract_right_panel_details(self) -> Dict[str, Any]:
        """Extract job details from the right panel (no navigation needed)."""
        js_details = """
        (function() {
            // Get the right panel / detail area
            const rightPanel = document.querySelector('.jobs-search__job-details, [class*="jobs-details"]') || document;

            // Job title - look for h1 or prominent title in right panel
            let title = '';
            const titleSelectors = [
                'h1',
                '[class*="job-title"]',
                '[class*="top-card"] h2',
                'a[href*="/jobs/view/"]',
            ];
            for (const sel of titleSelectors) {
                const el = rightPanel.querySelector(sel);
                if (el && el.innerText.trim().length > 3) {
                    title = el.innerText.trim().split('\\n')[0];
                    break;
                }
            }

            // Company name - often has a link to company page
            let company = '';
            const companySelectors = [
                'a[href*="/company/"]',
                '[class*="company"]',
                '[class*="primary-description"]',
            ];
            for (const sel of companySelectors) {
                const el = rightPanel.querySelector(sel);
                if (el && el.innerText.trim().length > 1) {
                    company = el.innerText.trim().split('\\n')[0];
                    break;
                }
            }

            // Location - look for location text near the top
            let location = '';
            const locMatch = rightPanel.innerText.match(/(Remote|On-site|Hybrid|[A-Z][a-z]+,\\s*[A-Z][a-z]+|[A-Z][a-z]+\\s*\\([^)]+\\))/);
            if (locMatch) location = locMatch[1];

            // "About the job" description - the main content
            let description = '';
            const descSelectors = [
                '#job-details',
                '[class*="description__text"]',
                '[class*="jobs-description"]',
                '[class*="job-details-about"]',
            ];
            for (const sel of descSelectors) {
                const el = document.querySelector(sel);
                if (el && el.innerText.length > 100) {
                    description = el.innerText;
                    break;
                }
            }

            // Fallback: look for "About the job" section
            if (!description) {
                const aboutHeader = [...document.querySelectorAll('h2, h3')].find(h => h.innerText.includes('About the job'));
                if (aboutHeader) {
                    const section = aboutHeader.closest('section') || aboutHeader.parentElement;
                    if (section) description = section.innerText;
                }
            }

            // Easy Apply check
            const easyApplyBtn = document.querySelector('button[aria-label*="Easy Apply"], [class*="easy-apply"]');
            const easyApply = !!easyApplyBtn || document.body.innerText.includes('Easy Apply');

            // Salary if available
            const salaryMatch = rightPanel.innerText.match(/\\$[\\d,]+(?:\\.\\d+)?(?:\\s*[-–]\\s*\\$[\\d,]+(?:\\.\\d+)?)?(?:\\/yr|\\/hr)?/);
            const salary = salaryMatch ? salaryMatch[0] : '';

            return {
                title: title,
                company: company,
                location: location,
                description: description.substring(0, 5000),
                easy_apply: easyApply,
                salary: salary,
            };
        })()
        """
        return await self.page.evaluate(js_details)

    async def search_jobs(
        self,
        query: str,
        location: str = "",
        filters: Optional[Dict[str, Any]] = None,
        max_jobs: int = 50,
        max_pages: int = 5,
        get_details: bool = True,
    ) -> List[Dict[str, Any]]:
        """
        Search LinkedIn jobs across multiple pages.

        Args:
            query: Job search query
            location: Location filter
            filters: Additional filters (remote, easy_apply)
            max_jobs: Maximum jobs to collect
            max_pages: Maximum pages to scrape (25 jobs per page)
            get_details: Whether to click each job for full details
        """
        filters = filters or {}

        # Build base search URL (properly encode special chars like C++)
        from urllib.parse import quote
        encoded_query = quote(query, safe='')  # Encode everything including +
        params = [f"keywords={encoded_query}"]
        if location:
            params.append(f"location={quote(location, safe='')}")
        if filters.get("remote"):
            params.append("f_WT=2")  # Remote filter
        if filters.get("easy_apply"):
            params.append("f_AL=true")  # Easy Apply filter

        base_url = f"https://www.linkedin.com/jobs/search/?{'&'.join(params)}"

        total_target = max_pages * 25  # Target jobs based on pages
        logger.info(f"[LinkedIn Fast] Searching: {query} in {location} (target: {min(max_jobs, total_target)} jobs)")

        all_jobs = []
        seen_ids = set()

        # Navigate to search page
        try:
            await self.page.goto(base_url, wait_until="domcontentloaded")
            await self._human_delay(3000, 5000)
        except Exception as e:
            logger.error(f"[LinkedIn Fast] Failed to load search page: {e}")
            return all_jobs

        # Keep scrolling and collecting until we have enough jobs
        stale_rounds = 0
        last_total = 0

        while len(all_jobs) < max_jobs and len(all_jobs) < total_target:
            # Scroll to load more jobs
            await self.page.evaluate("""() => {
                // Try multiple scroll strategies
                const lazyCol = document.querySelector('[data-component-type="LazyColumn"]');
                if (lazyCol) {
                    const p = lazyCol.closest('[style*="overflow"]') || lazyCol.parentElement;
                    if (p) { p.scrollBy(0, 800); return; }
                }
                const leftPanel = document.querySelector('.jobs-search-results-list, .scaffold-layout__list-container');
                if (leftPanel && leftPanel.scrollHeight > leftPanel.clientHeight) {
                    leftPanel.scrollBy(0, 800);
                    return;
                }
                const jobCard = document.querySelector('[data-view-name="job-card"], a[href*="/jobs/view/"]');
                if (jobCard) {
                    let el = jobCard.parentElement;
                    for (let i = 0; i < 10; i++) {
                        if (el && el.scrollHeight > el.clientHeight + 100) {
                            el.scrollBy(0, 800);
                            return;
                        }
                        el = el?.parentElement;
                    }
                }
                window.scrollBy(0, 800);
            }""")

            await self._human_delay(800, 1200)

            # Get all job IDs currently visible
            job_ids = await self.page.evaluate("""() => {
                const ids = [];
                document.querySelectorAll('a[href*="/jobs/view/"]').forEach(link => {
                    const m = link.href.match(/jobs\\/view\\/(\\d+)/);
                    if (m && !ids.includes(m[1])) ids.push(m[1]);
                });
                return ids;
            }""")

            # Find new jobs we haven't processed
            new_ids = [jid for jid in job_ids if jid not in seen_ids]

            if not new_ids:
                stale_rounds += 1

                # Try clicking "See more jobs" button if it exists
                clicked_more = await self.page.evaluate("""() => {
                    const seeMoreBtn = document.querySelector('button[aria-label*="more jobs"], button[aria-label*="See more"], .infinite-scroller__show-more-button, button.see-more');
                    if (seeMoreBtn) {
                        seeMoreBtn.click();
                        return true;
                    }
                    // Also try scrolling to bottom to trigger load
                    const container = document.querySelector('.jobs-search-results-list') || document.querySelector('.scaffold-layout__list-container');
                    if (container) {
                        container.scrollTop = container.scrollHeight;
                    }
                    return false;
                }""")

                if clicked_more:
                    logger.info("[LinkedIn Fast] Clicked 'See more jobs' button")
                    await self._human_delay(2000, 3000)
                    stale_rounds = 0
                    continue

                if stale_rounds >= 8:
                    # Click the "Next" button
                    logger.info("[LinkedIn Fast] Clicking Next button for pagination...")

                    clicked = await self.page.evaluate("""() => {
                        const nextBtn = document.querySelector('[aria-label="View next page"], button.jobs-search-pagination__button--next');
                        if (nextBtn && !nextBtn.disabled) {
                            nextBtn.click();
                            return 'clicked next';
                        }
                        return 'not found';
                    }""")

                    if clicked == 'clicked next':
                        logger.info("[LinkedIn Fast] Waiting for next page to load...")

                        # Wait 7 seconds, check, repeat up to 10 times
                        for wait_attempt in range(10):
                            await asyncio.sleep(7)

                            # Scroll job list to TOP to see new jobs
                            await self.page.evaluate("""() => {
                                const container = document.querySelector('.jobs-search-results-list, .scaffold-layout__list-container');
                                if (container) container.scrollTop = 0;
                                const lazyCol = document.querySelector('[data-component-type="LazyColumn"]');
                                if (lazyCol) {
                                    const p = lazyCol.closest('[style*="overflow"]') || lazyCol.parentElement;
                                    if (p) p.scrollTop = 0;
                                }
                            }""")

                            # Check if new jobs loaded
                            new_job_ids = await self.page.evaluate("""() => {
                                const ids = [];
                                document.querySelectorAll('a[href*="/jobs/view/"]').forEach(link => {
                                    const m = link.href.match(/jobs\\/view\\/(\\d+)/);
                                    if (m) ids.push(m[1]);
                                });
                                return ids;
                            }""")
                            new_count = len([jid for jid in new_job_ids if jid not in seen_ids])

                            if new_count >= 3:
                                logger.info(f"[LinkedIn Fast] Next page loaded with {new_count} new jobs")
                                break
                        else:
                            logger.info("[LinkedIn Fast] Next page never loaded, stopping pagination")
                            break

                        stale_rounds = 0
                        continue
                    else:
                        logger.info("[LinkedIn Fast] No more pages available")
                        break
                continue

            stale_rounds = 0

            # Process new jobs
            for job_id in new_ids:
                if len(all_jobs) >= max_jobs or len(all_jobs) >= total_target:
                    break

                seen_ids.add(job_id)

                # Click the job card
                clicked = await self.page.evaluate(f"""(jobId) => {{
                    const links = document.querySelectorAll('a[href*="/jobs/view/' + jobId + '"]');
                    for (const link of links) {{
                        const card = link.closest('li, div[class*="card"]');
                        if (card) {{
                            card.click();
                            return true;
                        }}
                        link.click();
                        return true;
                    }}
                    return false;
                }}""", job_id)

                if clicked:
                    await self._human_delay(600, 1000)

                    if get_details:
                        details = await self._extract_right_panel_details()
                        job = {
                            'id': job_id,
                            'url': f'https://www.linkedin.com/jobs/view/{job_id}',
                            **details
                        }
                    else:
                        job = {
                            'id': job_id,
                            'url': f'https://www.linkedin.com/jobs/view/{job_id}',
                            'title': '',
                            'company': '',
                            'location': '',
                        }

                    all_jobs.append(job)

            # Log progress
            if len(all_jobs) != last_total:
                logger.info(f"[LinkedIn Fast] Progress: {len(all_jobs)} jobs collected")
                last_total = len(all_jobs)

        logger.info(f"[LinkedIn Fast] Done! Collected {len(all_jobs)} jobs")
        return all_jobs


async def search_linkedin_jobs(
    query: str,
    location: str = "",
    max_jobs: int = 125,
    max_pages: int = 5,
    get_details: bool = True,
    headless: bool = False,
) -> List[Dict[str, Any]]:
    """
    Convenience function to search LinkedIn jobs.

    Usage:
        jobs = await search_linkedin_jobs("software engineer", "Remote", max_pages=5)
    """
    scraper = LinkedInFastScraper(headless=headless)
    try:
        await scraper.start()
        return await scraper.search_jobs(
            query, location, max_jobs=max_jobs, max_pages=max_pages, get_details=get_details
        )
    finally:
        await scraper.stop()


async def parallel_search_linkedin_jobs(
    queries: List[str],
    location: str = "",
    max_jobs_per_query: int = 25,
    headless: bool = False,
) -> Dict[str, List[Dict[str, Any]]]:
    """
    Search multiple queries in parallel using one browser with multiple tabs.

    Usage:
        results = await parallel_search_linkedin_jobs(
            ["software engineer", "backend developer", "python developer"],
            "Remote",
            max_jobs_per_query=25
        )
    """
    scraper = LinkedInFastScraper(headless=headless)
    results = {}

    try:
        await scraper.start()

        # Create tasks for parallel execution using different tabs
        async def search_in_tab(query: str) -> tuple:
            # Create a new page/tab for this search
            page = await scraper.context.new_page()

            # Build search URL
            params = [f"keywords={query.replace(' ', '%20')}"]
            if location:
                params.append(f"location={location.replace(' ', '%20')}")
            search_url = f"https://www.linkedin.com/jobs/search/?{'&'.join(params)}"

            await page.goto(search_url)
            await asyncio.sleep(2)

            all_jobs = []
            seen_ids = set()

            # Scroll until all jobs are loaded (improved multi-strategy scrolling)
            last_count = 0
            stale = 0
            for attempt in range(20):
                current_count = await page.evaluate("""() => {
                    const ids = new Set();
                    document.querySelectorAll('[data-view-name="job-card"], div[class*="job-card"], a[href*="/jobs/view/"]').forEach(el => {
                        const link = el.tagName === 'A' ? el : el.querySelector('a[href*="/jobs/view/"]');
                        if (link) {
                            const m = link.href.match(/jobs\\/view\\/(\\d+)/);
                            if (m) ids.add(m[1]);
                        }
                    });
                    return ids.size;
                }""")
                if current_count >= max_jobs_per_query:
                    break
                if current_count == last_count:
                    stale += 1
                    if stale >= 3:
                        break
                else:
                    stale = 0
                    last_count = current_count

                # Multi-strategy scroll
                await page.evaluate("""() => {
                    const lazyCol = document.querySelector('[data-component-type="LazyColumn"]');
                    if (lazyCol) {
                        const p = lazyCol.parentElement;
                        if (p) { p.scrollBy(0, 600); return; }
                    }
                    const jobCard = document.querySelector('[data-view-name="job-card"], a[href*="/jobs/view/"]');
                    if (jobCard) {
                        let el = jobCard.parentElement;
                        for (let i = 0; i < 10; i++) {
                            if (el && el.scrollHeight > el.clientHeight + 100) {
                                el.scrollBy(0, 600);
                                return;
                            }
                            el = el?.parentElement;
                        }
                    }
                    window.scrollBy(0, 600);
                }""")
                await asyncio.sleep(0.5)

            # Get job IDs
            job_ids = await page.evaluate("""() => {
                const ids = [];
                document.querySelectorAll('div[class*="job-card"], li[class*="job"]').forEach(card => {
                    const link = card.querySelector('a[href*="/jobs/view/"]');
                    if (link) {
                        const match = link.href.match(/jobs\\/view\\/(\\d+)/);
                        if (match) ids.push(match[1]);
                    }
                });
                return [...new Set(ids)];
            }""")

            # Click each card and extract details
            for job_id in job_ids[:max_jobs_per_query]:
                if job_id in seen_ids:
                    continue
                seen_ids.add(job_id)

                # Click the card
                clicked = await page.evaluate(f"""(jobId) => {{
                    const cards = document.querySelectorAll('div[class*="job-card"], li[class*="job"]');
                    for (const card of cards) {{
                        const link = card.querySelector('a[href*="/jobs/view/"]');
                        if (link && link.href.includes(jobId)) {{
                            card.click();
                            return true;
                        }}
                    }}
                    return false;
                }}""", job_id)

                if clicked:
                    await asyncio.sleep(0.5)

                    # Extract details from right panel
                    details = await page.evaluate("""() => {
                        const rightPanel = document.querySelector('.jobs-search__job-details') || document;

                        let title = '';
                        const titleEl = rightPanel.querySelector('h1, [class*="job-title"]');
                        if (titleEl) title = titleEl.innerText.trim().split('\\n')[0];

                        let company = '';
                        const companyEl = rightPanel.querySelector('a[href*="/company/"]');
                        if (companyEl) company = companyEl.innerText.trim().split('\\n')[0];

                        let description = '';
                        const descEl = document.querySelector('#job-details, [class*="description__text"]');
                        if (descEl) description = descEl.innerText;

                        const easyApply = !!document.querySelector('button[aria-label*="Easy Apply"]');

                        return { title, company, description: description.substring(0, 5000), easy_apply: easyApply };
                    }""")

                    all_jobs.append({
                        'id': job_id,
                        'url': f'https://www.linkedin.com/jobs/view/{job_id}',
                        **details
                    })

            await page.close()
            return (query, all_jobs)

        # Run all searches in parallel
        tasks = [search_in_tab(q) for q in queries]
        task_results = await asyncio.gather(*tasks, return_exceptions=True)

        for result in task_results:
            if isinstance(result, tuple):
                query, jobs = result
                results[query] = jobs
                logger.info(f"[LinkedIn Fast] '{query}': {len(jobs)} jobs")
            else:
                logger.error(f"Search failed: {result}")

    finally:
        await scraper.stop()

    return results


# CLI test
if __name__ == "__main__":
    import sys

    async def main():
        # Usage: python linkedin_fast.py "query" "location" pages
        # Example: python linkedin_fast.py "software engineer" "Remote" 5
        # Parallel: python linkedin_fast.py "query1,query2,query3" "Remote" 25

        # Check for multiple queries (comma-separated)
        if len(sys.argv) > 1 and "," in sys.argv[1]:
            queries = [q.strip() for q in sys.argv[1].split(",")]
            location = sys.argv[2] if len(sys.argv) > 2 else "Remote"
            max_jobs = int(sys.argv[3]) if len(sys.argv) > 3 else 25

            print(f"\nParallel search for {len(queries)} queries in {location}\n")

            results = await parallel_search_linkedin_jobs(queries, location, max_jobs_per_query=max_jobs)

            total = sum(len(jobs) for jobs in results.values())
            print(f"\n{'='*60}")
            print(f"Found {total} jobs total:\n")

            for query, jobs in results.items():
                print(f"\n--- {query}: {len(jobs)} jobs ---")
                for i, job in enumerate(jobs[:5], 1):
                    print(f"{i}. {job['title']} @ {job.get('company', 'N/A')}")
        else:
            query = sys.argv[1] if len(sys.argv) > 1 else "software engineer"
            location = sys.argv[2] if len(sys.argv) > 2 else "Remote"
            max_pages = int(sys.argv[3]) if len(sys.argv) > 3 else 5  # Default 5 pages

            max_jobs = max_pages * 25  # 25 jobs per page

            print(f"\nSearching LinkedIn: '{query}' in '{location}'")
            print(f"Pages: {max_pages} (max {max_jobs} jobs)\n")

            jobs = await search_linkedin_jobs(
                query, location, max_jobs=max_jobs, max_pages=max_pages, get_details=True
            )

            print(f"\n{'='*60}")
            print(f"Found {len(jobs)} jobs:\n")

            for i, job in enumerate(jobs[:15], 1):
                print(f"{i}. {job['title']}")
                print(f"   Company: {job['company']}")
                print(f"   Easy Apply: {job.get('easy_apply', False)}")
                print(f"   URL: {job['url']}")
                if job.get('description'):
                    print(f"   Description: {job['description'][:100]}...")
                print()

    asyncio.run(main())
