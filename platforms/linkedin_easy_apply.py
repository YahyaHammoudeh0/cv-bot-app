"""LinkedIn Easy Apply scraper using pure Playwright."""

import asyncio
import logging
import random
from typing import List, Dict, Any, Optional
from pathlib import Path
from dataclasses import dataclass, field

from playwright.async_api import async_playwright, Page, BrowserContext

logger = logging.getLogger(__name__)

# Browser profile for session persistence
PROFILE_DIR = Path("./data/browser_profile").absolute()


@dataclass
class FormField:
    """Represents a form field extracted from Easy Apply."""
    label: str
    field_type: str  # "text", "select", "radio", "checkbox", "textarea", "file"
    required: bool = False
    options: List[str] = field(default_factory=list)  # For select/radio
    value: str = ""  # Current/filled value
    selector: str = ""  # CSS selector to interact with field
    page_number: int = 1


@dataclass
class EasyApplyResult:
    """Result of Easy Apply scraping."""
    success: bool
    questions: List[FormField] = field(default_factory=list)
    error: str = ""
    pages_traversed: int = 0


class EasyApplyScraper:
    """Scraper for LinkedIn Easy Apply forms using pure Playwright."""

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
            channel="chrome",
        )
        self.page = self.context.pages[0] if self.context.pages else await self.context.new_page()
        logger.info("[Easy Apply] Browser started with persistent profile")

    async def stop(self):
        """Close browser."""
        if self.context:
            await self.context.close()
        if self._playwright:
            await self._playwright.stop()
        logger.info("[Easy Apply] Browser closed")

    async def _human_delay(self, min_ms: int = 500, max_ms: int = 1500):
        """Random human-like delay."""
        delay = random.randint(min_ms, max_ms) / 1000
        await asyncio.sleep(delay)

    async def scrape_questions(self, job_url: str, resume_pdf_path: Optional[str] = None) -> EasyApplyResult:
        """
        Scrape all questions from an Easy Apply form.

        This navigates through ALL pages of the form, extracts questions,
        fills with defaults to proceed, but STOPS before submitting.

        Args:
            job_url: LinkedIn job URL
            resume_pdf_path: Path to resume PDF for file upload fields

        Returns:
            EasyApplyResult with all questions found
        """
        all_questions = []
        page_number = 0

        try:
            # Navigate to job
            logger.info(f"[Easy Apply] Navigating to {job_url}")
            await self.page.goto(job_url, wait_until="domcontentloaded")
            await self._human_delay(2000, 3000)

            # Click Easy Apply button
            clicked = await self._click_easy_apply_button()
            if not clicked:
                return EasyApplyResult(success=False, error="Could not find Easy Apply button")

            await self._human_delay(1500, 2500)

            # Loop through form pages
            max_pages = 10  # Safety limit
            while page_number < max_pages:
                page_number += 1
                logger.info(f"[Easy Apply] Processing page {page_number}")

                # Check if we've reached the submit page
                if await self._is_submit_page():
                    logger.info("[Easy Apply] Reached submit page - stopping")
                    break

                # Extract questions from current page
                page_questions = await self._extract_form_fields(page_number)
                all_questions.extend(page_questions)
                logger.info(f"[Easy Apply] Found {len(page_questions)} questions on page {page_number}")

                # Fill required fields to enable Next button
                await self._fill_required_fields(page_questions, resume_pdf_path)
                await self._human_delay(500, 1000)

                # Try to click Next
                next_clicked = await self._click_next_button()
                if not next_clicked:
                    # Check if we're on submit page now
                    if await self._is_submit_page():
                        break
                    # Otherwise we might be stuck
                    logger.warning("[Easy Apply] Could not click Next - might be stuck")
                    break

                await self._human_delay(1000, 2000)

            # Close the modal without submitting
            await self._close_modal()

            return EasyApplyResult(
                success=True,
                questions=all_questions,
                pages_traversed=page_number
            )

        except Exception as e:
            logger.error(f"[Easy Apply] Error scraping: {e}")
            # Try to close modal
            try:
                await self._close_modal()
            except:
                pass
            return EasyApplyResult(success=False, error=str(e))

    async def submit_application(
        self,
        job_url: str,
        answers: Dict[str, str],
        resume_pdf_path: Optional[str] = None
    ) -> EasyApplyResult:
        """
        Submit an Easy Apply application with provided answers.

        Args:
            job_url: LinkedIn job URL
            answers: Dict mapping question labels to answers
            resume_pdf_path: Path to resume PDF

        Returns:
            EasyApplyResult indicating success/failure
        """
        page_number = 0

        try:
            # Navigate to job
            logger.info(f"[Easy Apply] Navigating to {job_url} for submission")
            await self.page.goto(job_url, wait_until="domcontentloaded")
            await self._human_delay(2000, 3000)

            # Click Easy Apply button
            clicked = await self._click_easy_apply_button()
            if not clicked:
                return EasyApplyResult(success=False, error="Could not find Easy Apply button")

            await self._human_delay(1500, 2500)

            # Loop through form pages
            max_pages = 10
            while page_number < max_pages:
                page_number += 1
                logger.info(f"[Easy Apply] Filling page {page_number}")

                # Extract questions from current page
                page_questions = await self._extract_form_fields(page_number)

                # Fill fields with provided answers
                await self._fill_fields_with_answers(page_questions, answers, resume_pdf_path)
                await self._human_delay(500, 1000)

                # Check if we're on submit page
                if await self._is_submit_page():
                    logger.info("[Easy Apply] On submit page - submitting")
                    submitted = await self._click_submit_button()
                    if submitted:
                        await self._human_delay(2000, 3000)
                        return EasyApplyResult(success=True, pages_traversed=page_number)
                    else:
                        return EasyApplyResult(success=False, error="Could not click Submit button")

                # Click Next
                next_clicked = await self._click_next_button()
                if not next_clicked:
                    if await self._is_submit_page():
                        continue
                    return EasyApplyResult(success=False, error="Could not proceed to next page")

                await self._human_delay(1000, 2000)

            return EasyApplyResult(success=False, error="Exceeded maximum pages")

        except Exception as e:
            logger.error(f"[Easy Apply] Error submitting: {e}")
            return EasyApplyResult(success=False, error=str(e))

    async def _click_easy_apply_button(self) -> bool:
        """Click the Easy Apply button on job page."""
        selectors = [
            'button[aria-label*="Easy Apply"]',
            'button:has-text("Easy Apply")',
            '.jobs-apply-button--top-card button',
            'button.jobs-apply-button',
        ]

        for selector in selectors:
            try:
                button = await self.page.query_selector(selector)
                if button and await button.is_visible():
                    await button.click()
                    logger.info(f"[Easy Apply] Clicked Easy Apply button: {selector}")
                    return True
            except Exception as e:
                logger.debug(f"[Easy Apply] Selector {selector} failed: {e}")
                continue

        return False

    async def _is_submit_page(self) -> bool:
        """Check if current page is the final submit page."""
        indicators = [
            'button[aria-label*="Submit application"]',
            'button:has-text("Submit application")',
            'button:has-text("Submit")',
            'h3:has-text("Review")',
        ]

        for selector in indicators:
            try:
                element = await self.page.query_selector(selector)
                if element and await element.is_visible():
                    return True
            except:
                continue

        # Also check page content
        try:
            content = await self.page.content()
            if "Review your application" in content or "Submit application" in content:
                return True
        except:
            pass

        return False

    async def _extract_form_fields(self, page_number: int) -> List[FormField]:
        """Extract all form fields from the current page."""
        fields = await self.page.evaluate("""() => {
            const fields = [];
            const seen = new Set();

            // Find the modal/form container
            const container = document.querySelector('[role="dialog"]')
                || document.querySelector('.jobs-easy-apply-modal')
                || document.body;

            // Text inputs
            container.querySelectorAll('input[type="text"], input[type="email"], input[type="tel"], input[type="number"]').forEach(input => {
                if (input.offsetHeight === 0) return;

                // Find label
                let label = '';
                const labelEl = input.closest('label')
                    || document.querySelector(`label[for="${input.id}"]`)
                    || input.previousElementSibling;
                if (labelEl) label = labelEl.textContent.trim();
                if (!label) label = input.placeholder || input.name || input.id || 'Unknown field';

                // Clean label
                label = label.replace(/\\s+/g, ' ').trim();
                if (label.length > 200) label = label.substring(0, 200);

                const key = `text_${label}`;
                if (seen.has(key)) return;
                seen.add(key);

                fields.push({
                    label: label,
                    field_type: 'text',
                    required: input.required || input.getAttribute('aria-required') === 'true',
                    options: [],
                    value: input.value,
                    selector: input.id ? `#${input.id}` : `input[name="${input.name}"]`,
                });
            });

            // Textareas
            container.querySelectorAll('textarea').forEach(textarea => {
                if (textarea.offsetHeight === 0) return;

                let label = '';
                const labelEl = document.querySelector(`label[for="${textarea.id}"]`)
                    || textarea.previousElementSibling;
                if (labelEl) label = labelEl.textContent.trim();
                if (!label) label = textarea.placeholder || 'Text response';

                label = label.replace(/\\s+/g, ' ').trim();

                const key = `textarea_${label}`;
                if (seen.has(key)) return;
                seen.add(key);

                fields.push({
                    label: label,
                    field_type: 'textarea',
                    required: textarea.required || textarea.getAttribute('aria-required') === 'true',
                    options: [],
                    value: textarea.value,
                    selector: textarea.id ? `#${textarea.id}` : `textarea[name="${textarea.name}"]`,
                });
            });

            // Select dropdowns
            container.querySelectorAll('select').forEach(select => {
                if (select.offsetHeight === 0) return;

                let label = '';
                const labelEl = document.querySelector(`label[for="${select.id}"]`)
                    || select.previousElementSibling;
                if (labelEl) label = labelEl.textContent.trim();
                if (!label) label = select.name || 'Select option';

                label = label.replace(/\\s+/g, ' ').trim();

                const key = `select_${label}`;
                if (seen.has(key)) return;
                seen.add(key);

                const options = Array.from(select.options)
                    .filter(o => o.value)
                    .map(o => o.text.trim());

                fields.push({
                    label: label,
                    field_type: 'select',
                    required: select.required,
                    options: options,
                    value: select.value,
                    selector: select.id ? `#${select.id}` : `select[name="${select.name}"]`,
                });
            });

            // Radio buttons (grouped by name)
            const radioGroups = {};
            container.querySelectorAll('input[type="radio"]').forEach(radio => {
                if (radio.offsetHeight === 0 && !radio.closest('fieldset')) return;

                const groupName = radio.name;
                if (!radioGroups[groupName]) {
                    // Find group label
                    let label = '';
                    const fieldset = radio.closest('fieldset');
                    if (fieldset) {
                        const legend = fieldset.querySelector('legend');
                        if (legend) label = legend.textContent.trim();
                    }
                    if (!label) label = groupName || 'Select one';

                    radioGroups[groupName] = {
                        label: label.replace(/\\s+/g, ' ').trim(),
                        field_type: 'radio',
                        required: radio.required,
                        options: [],
                        value: '',
                        selector: `input[name="${groupName}"]`,
                    };
                }

                // Get this option's label
                const optLabel = document.querySelector(`label[for="${radio.id}"]`);
                if (optLabel) {
                    radioGroups[groupName].options.push(optLabel.textContent.trim());
                }
                if (radio.checked) {
                    radioGroups[groupName].value = optLabel?.textContent.trim() || radio.value;
                }
            });
            fields.push(...Object.values(radioGroups));

            // File inputs
            container.querySelectorAll('input[type="file"]').forEach(fileInput => {
                let label = 'Upload file';
                const labelEl = document.querySelector(`label[for="${fileInput.id}"]`)
                    || fileInput.previousElementSibling;
                if (labelEl) label = labelEl.textContent.trim() || 'Upload file';

                fields.push({
                    label: label.replace(/\\s+/g, ' ').trim(),
                    field_type: 'file',
                    required: fileInput.required,
                    options: [],
                    value: '',
                    selector: fileInput.id ? `#${fileInput.id}` : 'input[type="file"]',
                });
            });

            // Checkboxes
            container.querySelectorAll('input[type="checkbox"]').forEach(checkbox => {
                if (checkbox.offsetHeight === 0) return;

                let label = '';
                const labelEl = document.querySelector(`label[for="${checkbox.id}"]`);
                if (labelEl) label = labelEl.textContent.trim();
                if (!label) label = checkbox.name || 'Checkbox';

                const key = `checkbox_${label}`;
                if (seen.has(key)) return;
                seen.add(key);

                fields.push({
                    label: label.replace(/\\s+/g, ' ').trim(),
                    field_type: 'checkbox',
                    required: checkbox.required,
                    options: ['Yes', 'No'],
                    value: checkbox.checked ? 'Yes' : 'No',
                    selector: checkbox.id ? `#${checkbox.id}` : `input[name="${checkbox.name}"]`,
                });
            });

            return fields;
        }""")

        # Convert to FormField objects
        form_fields = []
        for f in fields:
            form_fields.append(FormField(
                label=f.get('label', 'Unknown'),
                field_type=f.get('field_type', 'text'),
                required=f.get('required', False),
                options=f.get('options', []),
                value=f.get('value', ''),
                selector=f.get('selector', ''),
                page_number=page_number,
            ))

        return form_fields

    async def _fill_required_fields(self, fields: List[FormField], resume_pdf_path: Optional[str] = None):
        """Fill required fields with default values to enable navigation."""
        for field in fields:
            if not field.required and field.value:
                continue  # Skip non-required filled fields

            try:
                await self._fill_single_field(field, "", resume_pdf_path)
            except Exception as e:
                logger.warning(f"[Easy Apply] Could not fill field '{field.label}': {e}")

    async def _fill_fields_with_answers(
        self,
        fields: List[FormField],
        answers: Dict[str, str],
        resume_pdf_path: Optional[str] = None
    ):
        """Fill fields with provided answers."""
        for field in fields:
            answer = answers.get(field.label, "")
            try:
                await self._fill_single_field(field, answer, resume_pdf_path)
            except Exception as e:
                logger.warning(f"[Easy Apply] Could not fill field '{field.label}': {e}")

    async def _fill_single_field(self, field: FormField, answer: str, resume_pdf_path: Optional[str] = None):
        """Fill a single form field."""
        label_lower = field.label.lower()

        # Determine value to use
        if answer:
            value = answer
        elif field.value:
            value = field.value  # Keep existing value
        else:
            # Use intelligent defaults
            value = self._get_default_value(field)

        if not value and field.field_type not in ['file', 'checkbox']:
            return  # Skip if no value

        try:
            if field.field_type == 'text':
                if field.selector:
                    await self.page.fill(field.selector, value)
                else:
                    # Try to find by label
                    await self.page.get_by_label(field.label).fill(value)

            elif field.field_type == 'textarea':
                if field.selector:
                    await self.page.fill(field.selector, value)
                else:
                    await self.page.get_by_label(field.label).fill(value)

            elif field.field_type == 'select':
                if field.selector:
                    # Try to select by value or text
                    try:
                        await self.page.select_option(field.selector, value)
                    except:
                        # Try selecting by index if value doesn't match
                        if field.options:
                            await self.page.select_option(field.selector, index=1)

            elif field.field_type == 'radio':
                # Click the radio button with matching label
                try:
                    await self.page.click(f'label:has-text("{value}")')
                except:
                    # Try clicking first option
                    if field.options:
                        await self.page.click(f'label:has-text("{field.options[0]}")')

            elif field.field_type == 'checkbox':
                if value.lower() in ['yes', 'true', '1']:
                    checkbox = await self.page.query_selector(field.selector)
                    if checkbox and not await checkbox.is_checked():
                        await checkbox.check()

            elif field.field_type == 'file':
                if resume_pdf_path and Path(resume_pdf_path).exists():
                    file_input = await self.page.query_selector(field.selector)
                    if file_input:
                        await file_input.set_input_files(resume_pdf_path)
                        logger.info(f"[Easy Apply] Uploaded file: {resume_pdf_path}")

        except Exception as e:
            logger.debug(f"[Easy Apply] Error filling {field.label}: {e}")

    def _get_default_value(self, field: FormField) -> str:
        """Get intelligent default value for a field."""
        label_lower = field.label.lower()

        # Phone number patterns
        if any(x in label_lower for x in ['phone', 'mobile', 'tel']):
            return "5555555555"

        # Years of experience patterns
        if 'year' in label_lower and 'experience' in label_lower:
            return "3"

        # Work authorization
        if 'authorized' in label_lower or 'authorization' in label_lower:
            if field.field_type == 'radio' and field.options:
                # Look for "Yes" option
                for opt in field.options:
                    if 'yes' in opt.lower():
                        return opt
                return field.options[0]
            return "Yes"

        # Sponsorship
        if 'sponsor' in label_lower:
            if field.field_type == 'radio' and field.options:
                for opt in field.options:
                    if 'no' in opt.lower():
                        return opt
                return field.options[0]
            return "No"

        # City/Location
        if 'city' in label_lower:
            return "San Francisco"
        if 'state' in label_lower:
            return "California"
        if 'country' in label_lower:
            return "United States"
        if 'zip' in label_lower or 'postal' in label_lower:
            return "94102"

        # For select/radio, return first option
        if field.field_type in ['select', 'radio'] and field.options:
            return field.options[0]

        return ""

    async def _click_next_button(self) -> bool:
        """Click the Next/Continue button."""
        selectors = [
            'button[aria-label*="Continue"]',
            'button[aria-label*="Next"]',
            'button:has-text("Next")',
            'button:has-text("Continue")',
            'button:has-text("Review")',
        ]

        for selector in selectors:
            try:
                button = await self.page.query_selector(selector)
                if button and await button.is_visible() and await button.is_enabled():
                    await button.click()
                    logger.info(f"[Easy Apply] Clicked Next button: {selector}")
                    return True
            except Exception as e:
                logger.debug(f"[Easy Apply] Next button selector {selector} failed: {e}")
                continue

        return False

    async def _click_submit_button(self) -> bool:
        """Click the Submit button."""
        selectors = [
            'button[aria-label*="Submit application"]',
            'button:has-text("Submit application")',
            'button:has-text("Submit")',
        ]

        for selector in selectors:
            try:
                button = await self.page.query_selector(selector)
                if button and await button.is_visible() and await button.is_enabled():
                    await button.click()
                    logger.info(f"[Easy Apply] Clicked Submit button: {selector}")
                    return True
            except Exception as e:
                logger.debug(f"[Easy Apply] Submit button selector {selector} failed: {e}")
                continue

        return False

    async def _close_modal(self):
        """Close the Easy Apply modal without submitting."""
        selectors = [
            'button[aria-label="Dismiss"]',
            'button[aria-label="Close"]',
            '[data-test-modal-close-btn]',
            '.artdeco-modal__dismiss',
        ]

        for selector in selectors:
            try:
                button = await self.page.query_selector(selector)
                if button and await button.is_visible():
                    await button.click()
                    logger.info("[Easy Apply] Closed modal")
                    await self._human_delay(500, 1000)
                    return
            except:
                continue

        # Fallback: press Escape
        try:
            await self.page.keyboard.press("Escape")
            logger.info("[Easy Apply] Closed modal with Escape key")
        except:
            pass


async def scrape_easy_apply_questions(job_url: str, resume_pdf_path: Optional[str] = None) -> EasyApplyResult:
    """
    Convenience function to scrape Easy Apply questions.

    Args:
        job_url: LinkedIn job URL
        resume_pdf_path: Optional path to resume PDF

    Returns:
        EasyApplyResult with questions
    """
    scraper = EasyApplyScraper(headless=False)
    try:
        await scraper.start()
        result = await scraper.scrape_questions(job_url, resume_pdf_path)
        return result
    finally:
        await scraper.stop()


async def submit_easy_apply(
    job_url: str,
    answers: Dict[str, str],
    resume_pdf_path: Optional[str] = None
) -> EasyApplyResult:
    """
    Convenience function to submit Easy Apply application.

    Args:
        job_url: LinkedIn job URL
        answers: Dict mapping question labels to answers
        resume_pdf_path: Optional path to resume PDF

    Returns:
        EasyApplyResult indicating success/failure
    """
    scraper = EasyApplyScraper(headless=False)
    try:
        await scraper.start()
        result = await scraper.submit_application(job_url, answers, resume_pdf_path)
        return result
    finally:
        await scraper.stop()
