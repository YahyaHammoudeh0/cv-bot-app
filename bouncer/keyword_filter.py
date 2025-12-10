"""Fast keyword-based pre-filter for visa eligibility (no API call)."""

from enum import Enum
from typing import Tuple, List
from dataclasses import dataclass


class EligibilityResult(Enum):
    """Result of eligibility check."""

    ELIGIBLE = "eligible"
    INELIGIBLE = "ineligible"
    AMBIGUOUS = "ambiguous"


@dataclass
class FilterResult:
    """Result of keyword filter."""

    result: EligibilityResult
    matched_keywords: List[str]
    explanation: str


class KeywordFilter:
    """Fast keyword-based pre-filter for visa eligibility (no API call)."""

    # Red flag keywords - immediate rejection
    HARD_NO_KEYWORDS = [
        # Citizenship requirements
        "us citizen only",
        "u.s. citizen only",
        "us citizens only",
        "must be a u.s. citizen",
        "must be a us citizen",
        "citizenship required",
        "us citizenship required",
        "american citizen",
        "citizen of the united states",
        "us persons only",
        "permanent residents only",
        "green card holder only",
        "green card required",
        # Security clearance
        "security clearance required",
        "active clearance required",
        "top secret clearance",
        "ts/sci clearance",
        "secret clearance",
        "clearance is required",
        "must have active clearance",
        "must hold security clearance",
        "dod clearance",
        # No sponsorship
        "no sponsorship",
        "not able to sponsor",
        "cannot sponsor",
        "will not sponsor",
        "unable to sponsor",
        "not offering sponsorship",
        "sponsorship is not available",
        "no visa sponsorship",
        "not provide sponsorship",
        "does not sponsor",
        "we do not sponsor",
        "sponsorship not available",
        "without sponsorship",
        # Work authorization requirements
        "must be authorized to work without sponsorship",
        "must be legally authorized without sponsorship",
        "authorized to work in the us without sponsorship",
        "legally authorized to work without visa sponsorship",
        "work authorization required without sponsorship",
        # ITAR/Export control
        "itar compliance",
        "itar restricted",
        "export control",
        "export controlled",
        "itar regulations",
        # Government/Federal
        "federal position",
        "government contractor",
        "federal contractor",
        "government agency",
        # Location restrictions
        "must reside in",
        "local candidates only",
        "candidates must live in",
        "must be located in",
        "on-site only",
        "no remote",
    ]

    # Green flag keywords - likely eligible
    GREEN_KEYWORDS = [
        # Sponsorship available
        "visa sponsorship available",
        "will sponsor",
        "sponsorship available",
        "h1b sponsor",
        "h-1b sponsor",
        "open to sponsorship",
        "sponsorship provided",
        "sponsor qualified candidates",
        "willing to sponsor",
        "can sponsor",
        "we sponsor",
        "offer sponsorship",
        "provides sponsorship",
        # Work authorization assistance
        "work authorization assistance",
        "relocation assistance",
        "relocation support",
        "relocation package",
        # International friendly
        "international candidates welcome",
        "global talent",
        "international applicants",
        "diverse candidates",
        "global remote",
        "work from anywhere",
        "remote worldwide",
        "fully remote global",
    ]

    # Ambiguous keywords - needs LLM review
    AMBIGUOUS_KEYWORDS = [
        "work authorization",
        "authorized to work",
        "eligible to work",
        "legal right to work",
        "sponsorship",  # mentioned but unclear
        "visa",
        "immigration status",
        "work permit",
        "employment authorization",
    ]

    def filter(self, job_text: str) -> FilterResult:
        """
        Quick keyword scan for visa eligibility.

        Args:
            job_text: Combined job title, description, requirements

        Returns:
            FilterResult with eligibility status and matched keywords
        """
        text_lower = job_text.lower()
        matched_red = []
        matched_green = []
        matched_ambiguous = []

        # Check hard no keywords first (most important)
        for keyword in self.HARD_NO_KEYWORDS:
            if keyword in text_lower:
                matched_red.append(f"RED: {keyword}")

        # If any red flags found, immediately reject
        if matched_red:
            return FilterResult(
                result=EligibilityResult.INELIGIBLE,
                matched_keywords=matched_red,
                explanation=f"Rejected due to: {matched_red[0]}",
            )

        # Check green keywords
        for keyword in self.GREEN_KEYWORDS:
            if keyword in text_lower:
                matched_green.append(f"GREEN: {keyword}")

        # If green flags found, approve
        if matched_green:
            return FilterResult(
                result=EligibilityResult.ELIGIBLE,
                matched_keywords=matched_green,
                explanation=f"Approved due to: {matched_green[0]}",
            )

        # Check ambiguous keywords
        for keyword in self.AMBIGUOUS_KEYWORDS:
            if keyword in text_lower:
                matched_ambiguous.append(f"AMBIGUOUS: {keyword}")

        # If ambiguous keywords found, needs LLM review
        if matched_ambiguous:
            return FilterResult(
                result=EligibilityResult.AMBIGUOUS,
                matched_keywords=matched_ambiguous,
                explanation="Contains visa-related terms but unclear eligibility",
            )

        # No keywords found - needs LLM analysis
        return FilterResult(
            result=EligibilityResult.AMBIGUOUS,
            matched_keywords=["NO_KEYWORDS_FOUND"],
            explanation="No visa-related keywords found - needs LLM analysis",
        )

    def quick_reject(self, job_text: str) -> bool:
        """
        Quick check if job should be immediately rejected.

        Args:
            job_text: Job text to check

        Returns:
            True if should be rejected, False otherwise
        """
        result = self.filter(job_text)
        return result.result == EligibilityResult.INELIGIBLE

    def quick_approve(self, job_text: str) -> bool:
        """
        Quick check if job can be immediately approved.

        Args:
            job_text: Job text to check

        Returns:
            True if can be approved, False otherwise
        """
        result = self.filter(job_text)
        return result.result == EligibilityResult.ELIGIBLE
