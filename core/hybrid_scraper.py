"""Hybrid scraper: Playwright automation + LLM intelligence."""

import asyncio
import json
import re
from typing import List, Dict, Any, Optional
from playwright.async_api import async_playwright, Page, Browser, BrowserContext

# Try to import browser-use for LLM-assisted challenges
try:
    from browser_use import Agent, Browser as BrowserUse
    from browser_use.browser.profile import BrowserProfile
    BROWSER_USE_AVAILABLE = True
except ImportError:
    BROWSER_USE_AVAILABLE = False


class HybridScraper:
    """Reliable Playwright scraping with LLM-assisted form filling and CAPTCHA solving."""

    def __init__(self, llm=None):
        """Initialize with optional LLM for CAPTCHA/challenge solving.

        Args:
            llm: A LangChain-compatible LLM instance (e.g., ChatOpenRouter)
        """
        self.browser: Optional[Browser] = None
        self.context: Optional[BrowserContext] = None
        self.page: Optional[Page] = None
        self.playwright = None
        self.llm = llm  # For CAPTCHA solving via browser-use

    async def start(self, headless: bool = False, user_data_dir: str = None):
        """Start browser with optional persistent context for cookies."""
        self.playwright = await async_playwright().start()

        if user_data_dir:
            # Use persistent context to preserve cookies/login state
            self.context = await self.playwright.chromium.launch_persistent_context(
                user_data_dir,
                headless=headless,
                viewport={"width": 1920, "height": 1080},
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            )
            self.browser = None  # No separate browser in persistent mode
            self.page = self.context.pages[0] if self.context.pages else await self.context.new_page()
        else:
            self.browser = await self.playwright.chromium.launch(headless=headless)
            self.context = await self.browser.new_context(
                viewport={"width": 1920, "height": 1080},
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            )
            self.page = await self.context.new_page()

    async def stop(self):
        """Stop browser."""
        if self.context:
            await self.context.close()
        if self.browser:
            await self.browser.close()
        if self.playwright:
            await self.playwright.stop()

    async def _detect_challenge(self) -> Optional[str]:
        """Detect if page has a Cloudflare/CAPTCHA challenge.

        Returns:
            Challenge type ('cloudflare', 'captcha', 'recaptcha') or None
        """
        try:
            html = await self.page.content()
            title = await self.page.title()

            # Cloudflare challenge indicators
            cloudflare_indicators = [
                "Just a moment",
                "Checking your browser",
                "cf-browser-verification",
                "challenge-platform",
                "cf_chl_opt",
                "Cloudflare",
                "ray ID",
            ]

            for indicator in cloudflare_indicators:
                if indicator.lower() in html.lower() or indicator.lower() in title.lower():
                    print(f"[Challenge] Detected Cloudflare challenge")
                    return "cloudflare"

            # reCAPTCHA indicators
            if "recaptcha" in html.lower() or "g-recaptcha" in html.lower():
                print(f"[Challenge] Detected reCAPTCHA")
                return "recaptcha"

            # Generic CAPTCHA
            if "captcha" in html.lower():
                print(f"[Challenge] Detected CAPTCHA")
                return "captcha"

            # Indeed specific challenge
            if "verify you are human" in html.lower():
                print(f"[Challenge] Detected human verification")
                return "human_verify"

            return None

        except Exception as e:
            print(f"[Challenge] Detection error: {e}")
            return None

    async def _solve_challenge_with_llm(self, challenge_type: str, target_url: str) -> bool:
        """Use LLM (via browser-use) to solve the challenge.

        Args:
            challenge_type: Type of challenge detected
            target_url: URL we're trying to reach

        Returns:
            True if challenge was solved successfully
        """
        if not self.llm:
            print(f"[Challenge] LLM not configured for solving {challenge_type}")
            return False

        if not BROWSER_USE_AVAILABLE:
            print(f"[Challenge] browser-use not available for solving {challenge_type}")
            return False

        print(f"[Challenge] Using LLM (browser-use) to solve {challenge_type}...")

        try:
            # Create a task for the LLM to solve the challenge
            if challenge_type == "cloudflare":
                task = f"""Navigate to {target_url} and complete the Cloudflare verification:
                1. The page has a Cloudflare challenge
                2. Look for a checkbox or "Verify you are human" button
                3. Click on it and wait for verification
                4. If there's a puzzle, solve it
                5. Wait for the actual page content to load
                Once the page loads with job listings, you're done."""

            elif challenge_type == "recaptcha":
                task = f"""Navigate to {target_url} and complete the reCAPTCHA:
                1. Click on the reCAPTCHA checkbox "I'm not a robot"
                2. If an image puzzle appears, solve it
                3. Wait for verification to complete
                4. The page should then load normally
                Once you see the actual page content, you're done."""

            elif challenge_type == "human_verify":
                task = f"""Navigate to {target_url} and complete verification:
                1. Complete any human verification required
                2. Click verification buttons or checkboxes
                3. Wait for the page to proceed
                Once you see the actual page content, you're done."""
            else:
                task = f"""Navigate to {target_url} and solve the {challenge_type} challenge
                so we can access the actual page content."""

            # Use browser-use with a fresh browser to solve the challenge
            profile = BrowserProfile(headless=False)
            browser = BrowserUse(browser_profile=profile)

            agent = Agent(
                task=task,
                llm=self.llm,
                browser=browser,
                use_vision=True,  # Vision helps with CAPTCHAs
            )

            # Run the agent
            result = await agent.run(max_steps=15)

            # Get cookies from browser-use session to transfer to our session
            if result.is_successful():
                print(f"[Challenge] LLM successfully solved {challenge_type}")

                # Try to get cookies and transfer them
                try:
                    bu_context = await browser.get_context()
                    if bu_context:
                        cookies = await bu_context.cookies()
                        if cookies:
                            await self.context.add_cookies(cookies)
                            print(f"[Challenge] Transferred {len(cookies)} cookies")
                except Exception as cookie_err:
                    print(f"[Challenge] Cookie transfer failed: {cookie_err}")

                await browser.close()

                # Retry navigation with new cookies
                await self.page.goto(target_url, wait_until="domcontentloaded", timeout=30000)
                await asyncio.sleep(2)

                return True
            else:
                print(f"[Challenge] LLM failed to solve {challenge_type}")
                await browser.close()
                return False

        except Exception as e:
            print(f"[Challenge] Error solving with LLM: {e}")
            import traceback
            traceback.print_exc()
            return False

    async def _handle_challenge_simple(self, challenge_type: str) -> bool:
        """Try simple approaches to solve challenges without LLM.

        Returns:
            True if challenge was handled
        """
        try:
            if challenge_type == "cloudflare":
                # Cloudflare often just needs to wait
                print("[Challenge] Waiting for Cloudflare to auto-verify...")

                # Look for the checkbox/button and click it
                selectors = [
                    'input[type="checkbox"]',
                    '#challenge-stage input',
                    '.cf-turnstile iframe',
                    'iframe[src*="challenges"]',
                ]

                for selector in selectors:
                    try:
                        el = await self.page.query_selector(selector)
                        if el:
                            # For iframes, we need to go inside
                            if 'iframe' in selector:
                                frame = await el.content_frame()
                                if frame:
                                    checkbox = await frame.query_selector('input[type="checkbox"]')
                                    if checkbox:
                                        await checkbox.click()
                                        await asyncio.sleep(5)
                                        return True
                            else:
                                await el.click()
                                await asyncio.sleep(5)
                                return True
                    except:
                        continue

                # Sometimes just waiting works
                await asyncio.sleep(10)

                # Check if we passed
                new_challenge = await self._detect_challenge()
                return new_challenge is None

            return False

        except Exception as e:
            print(f"[Challenge] Simple handling error: {e}")
            return False

    async def _navigate_with_challenge_handling(self, url: str, max_retries: int = 2) -> bool:
        """Navigate to URL and handle any challenges.

        Returns:
            True if navigation successful (no challenge or challenge solved)
        """
        try:
            await self.page.goto(url, wait_until="domcontentloaded", timeout=30000)
            await asyncio.sleep(2)

            # Check for challenges
            challenge = await self._detect_challenge()

            if challenge:
                # Try simple handling first
                solved = await self._handle_challenge_simple(challenge)

                if not solved and self.llm:
                    # Fall back to LLM
                    solved = await self._solve_challenge_with_llm(challenge, url)

                if solved:
                    # Verify we're past the challenge
                    await asyncio.sleep(2)
                    new_challenge = await self._detect_challenge()
                    if new_challenge:
                        print(f"[Challenge] Still blocked after solving attempt")
                        return False
                    return True
                else:
                    return False

            return True

        except Exception as e:
            print(f"[Navigate] Error: {e}")
            return False

    async def search_linkedin(
        self,
        query: str,
        location: str,
        max_pages: int = 5,
        filters: Optional[Dict[str, Any]] = None
    ) -> List[Dict[str, Any]]:
        """Search LinkedIn jobs with direct Playwright control."""
        filters = filters or {}
        all_jobs = []

        print(f"[LinkedIn] Searching for '{query}' in '{location}'...")

        # Build search URL directly
        base_url = "https://www.linkedin.com/jobs/search/?"
        params = {
            "keywords": query,
            "location": location,
            "f_WT": "2" if filters.get("remote") or "remote" in location.lower() else "",
        }
        search_url = base_url + "&".join(f"{k}={v}" for k, v in params.items() if v)

        for page_num in range(max_pages):
            start = page_num * 25
            page_url = f"{search_url}&start={start}"

            print(f"[LinkedIn] Page {page_num + 1}/{max_pages} (start={start})...")

            try:
                # Navigate with challenge handling
                success = await self._navigate_with_challenge_handling(page_url)
                if not success:
                    print(f"[LinkedIn] Failed to navigate to page {page_num + 1}")
                    break

                await asyncio.sleep(1)  # Let JS load

                # Scroll to load lazy content
                await self._scroll_job_list()

                # Extract jobs via JavaScript
                jobs = await self._extract_linkedin_jobs()

                if jobs:
                    all_jobs.extend(jobs)
                    print(f"[LinkedIn] Found {len(jobs)} jobs on page {page_num + 1}")
                else:
                    print(f"[LinkedIn] No jobs found on page {page_num + 1}, stopping")
                    break

            except Exception as e:
                print(f"[LinkedIn] Error on page {page_num + 1}: {e}")
                break

        # Deduplicate by URL
        seen = set()
        unique_jobs = []
        for job in all_jobs:
            if job.get("url") and job["url"] not in seen:
                seen.add(job["url"])
                unique_jobs.append(job)

        print(f"[LinkedIn] Total unique jobs: {len(unique_jobs)}")
        return unique_jobs

    async def _scroll_job_list(self):
        """Scroll the job list panel to load all jobs."""
        # Try to find and scroll the job list container
        selectors = [
            ".jobs-search-results-list",
            ".scaffold-layout__list",
            "[class*='jobs-search-results']",
        ]

        for selector in selectors:
            try:
                element = await self.page.query_selector(selector)
                if element:
                    # Scroll multiple times
                    for _ in range(5):
                        await element.evaluate("el => el.scrollTop += 500")
                        await asyncio.sleep(0.3)
                    return
            except:
                pass

        # Fallback: scroll the whole page
        for _ in range(5):
            await self.page.evaluate("window.scrollBy(0, 500)")
            await asyncio.sleep(0.3)

    async def _extract_linkedin_jobs(self) -> List[Dict[str, Any]]:
        """Extract job listings from LinkedIn page."""
        js_extract = """() => {
            const jobs = [];
            const cards = document.querySelectorAll('.job-card-container, .jobs-search-results__list-item, [data-job-id]');
            cards.forEach(card => {
                const titleEl = card.querySelector('.job-card-list__title, .job-card-container__link, a[href*="/jobs/view/"]');
                const companyEl = card.querySelector('.job-card-container__primary-description, .artdeco-entity-lockup__subtitle');
                const locationEl = card.querySelector('.job-card-container__metadata-item, .artdeco-entity-lockup__caption');
                const easyApplyEl = card.querySelector('.job-card-container__apply-method, [class*="easy-apply"]');

                let url = '';
                const linkEl = card.querySelector('a[href*="/jobs/view/"]');
                if (linkEl) url = linkEl.href.split('?')[0];

                if (titleEl && url) {
                    jobs.push({
                        title: titleEl.textContent.trim(),
                        company: companyEl ? companyEl.textContent.trim() : '',
                        location: locationEl ? locationEl.textContent.trim() : '',
                        url: url,
                        easy_apply: !!easyApplyEl,
                        platform: 'linkedin'
                    });
                }
            });
            return jobs;
        }"""

        try:
            return await self.page.evaluate(js_extract)
        except Exception as e:
            print(f"[LinkedIn] Extract error: {e}")
            return []

    async def search_indeed(
        self,
        query: str,
        location: str,
        max_pages: int = 5,
        filters: Optional[Dict[str, Any]] = None
    ) -> List[Dict[str, Any]]:
        """Search Indeed jobs with direct Playwright control and challenge handling."""
        filters = filters or {}
        all_jobs = []

        print(f"[Indeed] Searching for '{query}' in '{location}'...")

        for page_num in range(max_pages):
            start = page_num * 10

            # Build URL
            url = f"https://www.indeed.com/jobs?q={query}&l={location}&start={start}"
            if filters.get("remote") or "remote" in location.lower():
                url += "&sc=0kf%3Aattr%28DSQF7%29%3B"  # Remote filter

            print(f"[Indeed] Page {page_num + 1}/{max_pages}...")

            try:
                # Navigate with challenge handling
                success = await self._navigate_with_challenge_handling(url)
                if not success:
                    print(f"[Indeed] Failed to navigate to page {page_num + 1}")
                    break

                # Scroll to load content
                for _ in range(3):
                    await self.page.evaluate("window.scrollBy(0, 500)")
                    await asyncio.sleep(0.3)

                # Extract jobs
                jobs = await self._extract_indeed_jobs()

                if jobs:
                    all_jobs.extend(jobs)
                    print(f"[Indeed] Found {len(jobs)} jobs on page {page_num + 1}")
                else:
                    print(f"[Indeed] No jobs found on page {page_num + 1}, stopping")
                    break

            except Exception as e:
                print(f"[Indeed] Error on page {page_num + 1}: {e}")
                break

        # Deduplicate
        seen = set()
        unique_jobs = []
        for job in all_jobs:
            if job.get("url") and job["url"] not in seen:
                seen.add(job["url"])
                unique_jobs.append(job)

        print(f"[Indeed] Total unique jobs: {len(unique_jobs)}")
        return unique_jobs

    async def _extract_indeed_jobs(self) -> List[Dict[str, Any]]:
        """Extract job listings from Indeed page."""
        js_extract = """() => {
            const jobs = [];
            const cards = document.querySelectorAll('.job_seen_beacon, .jobsearch-ResultsList > li, [data-jk]');
            cards.forEach(card => {
                const titleEl = card.querySelector('.jobTitle, h2.jobTitle a, a[data-jk]');
                const companyEl = card.querySelector('.companyName, [data-testid="company-name"]');
                const locationEl = card.querySelector('.companyLocation, [data-testid="text-location"]');
                const salaryEl = card.querySelector('.salary-snippet-container, .estimated-salary');
                const easyApplyEl = card.querySelector('.iaLabel, .easily-apply-badge');

                let url = '';
                const linkEl = card.querySelector('a[href*="/viewjob"], a[data-jk], h2.jobTitle a');
                if (linkEl) {
                    url = linkEl.href;
                    if (!url.startsWith('http')) url = 'https://www.indeed.com' + url;
                    url = url.split('&')[0];
                }

                if (titleEl && url) {
                    jobs.push({
                        title: titleEl.textContent.trim(),
                        company: companyEl ? companyEl.textContent.trim() : '',
                        location: locationEl ? locationEl.textContent.trim() : '',
                        url: url,
                        salary: salaryEl ? salaryEl.textContent.trim() : '',
                        easy_apply: !!easyApplyEl,
                        platform: 'indeed'
                    });
                }
            });
            return jobs;
        }"""

        try:
            return await self.page.evaluate(js_extract)
        except Exception as e:
            print(f"[Indeed] Extract error: {e}")
            return []

    async def search_bayt(
        self,
        query: str,
        location: str,
        max_pages: int = 5,
        filters: Optional[Dict[str, Any]] = None
    ) -> List[Dict[str, Any]]:
        """Search Bayt jobs with direct Playwright control."""
        all_jobs = []

        print(f"[Bayt] Searching for '{query}'...")

        for page_num in range(1, max_pages + 1):
            url = f"https://www.bayt.com/en/international/jobs/?q={query}&page={page_num}"

            print(f"[Bayt] Page {page_num}/{max_pages}...")

            try:
                # Navigate with challenge handling
                success = await self._navigate_with_challenge_handling(url)
                if not success:
                    print(f"[Bayt] Failed to navigate to page {page_num}")
                    break

                # Scroll
                for _ in range(3):
                    await self.page.evaluate("window.scrollBy(0, 500)")
                    await asyncio.sleep(0.3)

                # Extract jobs
                jobs = await self._extract_bayt_jobs()

                if jobs:
                    all_jobs.extend(jobs)
                    print(f"[Bayt] Found {len(jobs)} jobs on page {page_num}")
                else:
                    print(f"[Bayt] No jobs found on page {page_num}, stopping")
                    break

            except Exception as e:
                print(f"[Bayt] Error on page {page_num}: {e}")
                break

        # Deduplicate
        seen = set()
        unique_jobs = []
        for job in all_jobs:
            if job.get("url") and job["url"] not in seen:
                seen.add(job["url"])
                unique_jobs.append(job)

        print(f"[Bayt] Total unique jobs: {len(unique_jobs)}")
        return unique_jobs

    async def _extract_bayt_jobs(self) -> List[Dict[str, Any]]:
        """Extract job listings from Bayt page."""
        js_extract = """() => {
            const jobs = [];
            const cards = document.querySelectorAll('[data-js-job], .jb-card, li[id^="job_"]');
            cards.forEach(card => {
                const titleEl = card.querySelector('h2 a, .jb-title a, a[href*="/job/"]');
                const companyEl = card.querySelector('.jb-company, .company-name');
                const locationEl = card.querySelector('.jb-loc, .location');
                const salaryEl = card.querySelector('.jb-salary, .salary');

                let url = '';
                const linkEl = card.querySelector('a[href*="/job/"], h2 a');
                if (linkEl) {
                    url = linkEl.href;
                    if (!url.startsWith('http')) url = 'https://www.bayt.com' + linkEl.getAttribute('href');
                }

                if (titleEl && url) {
                    jobs.push({
                        title: titleEl.textContent.trim(),
                        company: companyEl ? companyEl.textContent.trim() : '',
                        location: locationEl ? locationEl.textContent.trim() : '',
                        url: url,
                        salary: salaryEl ? salaryEl.textContent.trim() : '',
                        platform: 'bayt'
                    });
                }
            });
            return jobs;
        }"""

        try:
            return await self.page.evaluate(js_extract)
        except Exception as e:
            print(f"[Bayt] Extract error: {e}")
            return []

    async def get_job_details(self, job_url: str) -> Dict[str, Any]:
        """Get full job details using LLM to parse the page."""
        try:
            await self.page.goto(job_url, wait_until="domcontentloaded", timeout=30000)
            await asyncio.sleep(2)

            # Extract text content
            content = await self.page.evaluate("""() => {
                const main = document.querySelector('main, article, .job-description, #job-details, .description');
                return main ? main.innerText : document.body.innerText.substring(0, 10000);
            }""")

            if self.llm and content:
                # Use LLM to extract structured info
                prompt = f"""Extract job details from this text. Return JSON with:
- description: full job description
- requirements: list of requirements/qualifications
- salary: salary if mentioned
- visa_sponsorship: true/false/unknown if visa sponsorship is mentioned

Text:
{content[:5000]}

Return only valid JSON."""

                response = await self.llm.ainvoke(prompt)
                try:
                    return json.loads(response.content)
                except:
                    return {"description": content[:2000]}

            return {"description": content[:2000] if content else ""}

        except Exception as e:
            print(f"Error getting job details: {e}")
            return {}

    async def apply_to_job(
        self,
        job_url: str,
        applicant_data: Dict[str, str],
        resume_path: str,
        cover_letter: Optional[str] = None
    ) -> Dict[str, Any]:
        """Apply to a job with LLM assistance for form filling."""
        try:
            await self.page.goto(job_url, wait_until="domcontentloaded", timeout=30000)
            await asyncio.sleep(2)

            # Find apply button
            apply_selectors = [
                'button:has-text("Apply")',
                'a:has-text("Apply")',
                '[data-test="apply-button"]',
                '.jobs-apply-button',
                '.apply-button',
            ]

            for selector in apply_selectors:
                try:
                    btn = await self.page.query_selector(selector)
                    if btn and await btn.is_visible():
                        await btn.click()
                        await asyncio.sleep(2)
                        break
                except:
                    continue

            # Try to fill form fields
            await self._fill_application_form(applicant_data, resume_path, cover_letter)

            return {"success": True, "message": "Application form filled"}

        except Exception as e:
            return {"success": False, "message": str(e)}

    async def _fill_application_form(
        self,
        applicant_data: Dict[str, str],
        resume_path: str,
        cover_letter: Optional[str] = None
    ):
        """Fill application form fields."""
        # Common field mappings
        field_mappings = {
            "name": ['input[name*="name"]', 'input[placeholder*="name"]', '#name'],
            "email": ['input[type="email"]', 'input[name*="email"]', '#email'],
            "phone": ['input[type="tel"]', 'input[name*="phone"]', '#phone'],
            "linkedin": ['input[name*="linkedin"]', 'input[placeholder*="linkedin"]'],
        }

        for field, selectors in field_mappings.items():
            value = applicant_data.get(field)
            if not value:
                continue

            for selector in selectors:
                try:
                    el = await self.page.query_selector(selector)
                    if el and await el.is_visible():
                        await el.fill(value)
                        break
                except:
                    continue

        # Upload resume
        try:
            file_input = await self.page.query_selector('input[type="file"]')
            if file_input:
                await file_input.set_input_files(resume_path)
        except Exception as e:
            print(f"Resume upload error: {e}")

        # Fill cover letter if field exists
        if cover_letter:
            try:
                textarea = await self.page.query_selector('textarea[name*="cover"], textarea[placeholder*="cover"]')
                if textarea:
                    await textarea.fill(cover_letter)
            except:
                pass


async def test_hybrid_scraper():
    """Test the hybrid scraper with LLM for challenge solving."""
    import sys
    sys.path.insert(0, "/home/yahyahammoudeh/Documents/CV Bot")

    from config.settings import settings
    from browser_use.llm.openrouter.chat import ChatOpenRouter

    # Initialize LLM for challenge solving
    llm = ChatOpenRouter(
        model=settings.llm_model,
        api_key=settings.openrouter_api_key,
        base_url=settings.openrouter_base_url,
        temperature=0.3,
    )

    scraper = HybridScraper(llm=llm)

    try:
        # Use persistent browser profile for cookies
        user_data_dir = "/home/yahyahammoudeh/.browser_profile"
        await scraper.start(headless=False, user_data_dir=user_data_dir)

        # Test LinkedIn (needs login cookies)
        linkedin_jobs = await scraper.search_linkedin(
            query="Python Developer",
            location="Remote",
            max_pages=3
        )
        print(f"\nLinkedIn results: {len(linkedin_jobs)} jobs")
        for job in linkedin_jobs[:3]:
            print(f"  - {job['title']} @ {job['company']}")

        # Test Indeed (may have Cloudflare)
        indeed_jobs = await scraper.search_indeed(
            query="Python Developer",
            location="Remote",
            max_pages=3
        )
        print(f"\nIndeed results: {len(indeed_jobs)} jobs")
        for job in indeed_jobs[:3]:
            print(f"  - {job['title']} @ {job['company']}")

        # Test Bayt
        bayt_jobs = await scraper.search_bayt(
            query="Software Engineer",
            location="Remote",
            max_pages=3
        )
        print(f"\nBayt results: {len(bayt_jobs)} jobs")
        for job in bayt_jobs[:3]:
            print(f"  - {job['title']} @ {job['company']}")

        total = len(linkedin_jobs) + len(indeed_jobs) + len(bayt_jobs)
        print(f"\n=== TOTAL: {total} jobs ===")

    finally:
        await scraper.stop()


if __name__ == "__main__":
    asyncio.run(test_hybrid_scraper())
