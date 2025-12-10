"""Main Bouncer orchestration combining keyword and LLM filtering."""

from dataclasses import dataclass
from typing import Optional, Dict, Any
from datetime import datetime

from .keyword_filter import KeywordFilter, EligibilityResult, FilterResult
from .llm_filter import LLMEligibilityFilter, LLMFilterResult


@dataclass
class BouncerDecision:
    """Final decision from the Bouncer system."""

    eligible: bool
    confidence: float
    reason: str
    method: str  # "keyword" or "llm"
    recommendation: str  # "apply", "skip", "review_manually"
    details: Dict[str, Any]
    analyzed_at: datetime

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for database storage."""
        return {
            "eligible": self.eligible,
            "confidence": self.confidence,
            "reason": self.reason,
            "method": self.method,
            "recommendation": self.recommendation,
            "details": self.details,
            "analyzed_at": self.analyzed_at.isoformat(),
        }


class Bouncer:
    """Main eligibility checker combining keyword and LLM filtering."""

    def __init__(
        self,
        llm_client,
        conservative: bool = True,
        confidence_threshold: float = 0.7,
    ):
        """
        Initialize the Bouncer.

        Args:
            llm_client: LLM client for deep analysis
            conservative: If True, skip jobs with low confidence
            confidence_threshold: Minimum confidence to approve (when conservative)
        """
        self.keyword_filter = KeywordFilter()
        self.llm_filter = LLMEligibilityFilter(llm_client)
        self.conservative = conservative
        self.confidence_threshold = confidence_threshold

    def check(self, job_posting: Dict[str, str]) -> BouncerDecision:
        """
        Two-stage eligibility check.

        Stage 1: Fast keyword pre-filter (no API cost)
        Stage 2: LLM analysis for ambiguous cases

        Args:
            job_posting: Dict with title, company, location, description, requirements

        Returns:
            BouncerDecision with final eligibility decision
        """
        job_text = self._extract_text(job_posting)
        analyzed_at = datetime.utcnow()

        # Stage 1: Keyword filter (FREE)
        keyword_result = self.keyword_filter.filter(job_text)

        if keyword_result.result == EligibilityResult.INELIGIBLE:
            return BouncerDecision(
                eligible=False,
                confidence=0.95,
                reason=keyword_result.explanation,
                method="keyword",
                recommendation="skip",
                details={
                    "stage": "keyword_filter",
                    "keywords": keyword_result.matched_keywords,
                },
                analyzed_at=analyzed_at,
            )

        if keyword_result.result == EligibilityResult.ELIGIBLE:
            return BouncerDecision(
                eligible=True,
                confidence=0.85,
                reason=keyword_result.explanation,
                method="keyword",
                recommendation="apply",
                details={
                    "stage": "keyword_filter",
                    "keywords": keyword_result.matched_keywords,
                },
                analyzed_at=analyzed_at,
            )

        # Stage 2: LLM analysis for ambiguous cases
        llm_result = self.llm_filter.analyze(job_posting)

        # Apply conservative strategy
        eligible = llm_result.eligible
        confidence = llm_result.confidence
        recommendation = llm_result.recommendation

        if self.conservative and confidence < self.confidence_threshold:
            eligible = False
            recommendation = "skip"
            reason = f"Conservative skip: confidence {confidence:.2f} < threshold {self.confidence_threshold}"
        else:
            reason = llm_result.reason

        return BouncerDecision(
            eligible=eligible,
            confidence=confidence,
            reason=reason,
            method="llm",
            recommendation=recommendation,
            details={
                "stage": "llm_analysis",
                "keyword_result": keyword_result.matched_keywords,
                "red_flags": llm_result.red_flags,
                "positive_signals": llm_result.positive_signals,
                "raw_llm_response": llm_result.raw_response,
            },
            analyzed_at=analyzed_at,
        )

    async def check_async(self, job_posting: Dict[str, str]) -> BouncerDecision:
        """
        Async version of check.

        Args:
            job_posting: Dict with title, company, location, description, requirements

        Returns:
            BouncerDecision with final eligibility decision
        """
        job_text = self._extract_text(job_posting)
        analyzed_at = datetime.utcnow()

        # Stage 1: Keyword filter (FREE)
        keyword_result = self.keyword_filter.filter(job_text)

        if keyword_result.result == EligibilityResult.INELIGIBLE:
            return BouncerDecision(
                eligible=False,
                confidence=0.95,
                reason=keyword_result.explanation,
                method="keyword",
                recommendation="skip",
                details={
                    "stage": "keyword_filter",
                    "keywords": keyword_result.matched_keywords,
                },
                analyzed_at=analyzed_at,
            )

        if keyword_result.result == EligibilityResult.ELIGIBLE:
            return BouncerDecision(
                eligible=True,
                confidence=0.85,
                reason=keyword_result.explanation,
                method="keyword",
                recommendation="apply",
                details={
                    "stage": "keyword_filter",
                    "keywords": keyword_result.matched_keywords,
                },
                analyzed_at=analyzed_at,
            )

        # Stage 2: LLM analysis for ambiguous cases (async)
        llm_result = await self.llm_filter.analyze_async(job_posting)

        # Apply conservative strategy
        eligible = llm_result.eligible
        confidence = llm_result.confidence
        recommendation = llm_result.recommendation

        if self.conservative and confidence < self.confidence_threshold:
            eligible = False
            recommendation = "skip"
            reason = f"Conservative skip: confidence {confidence:.2f} < threshold {self.confidence_threshold}"
        else:
            reason = llm_result.reason

        return BouncerDecision(
            eligible=eligible,
            confidence=confidence,
            reason=reason,
            method="llm",
            recommendation=recommendation,
            details={
                "stage": "llm_analysis",
                "keyword_result": keyword_result.matched_keywords,
                "red_flags": llm_result.red_flags,
                "positive_signals": llm_result.positive_signals,
                "raw_llm_response": llm_result.raw_response,
            },
            analyzed_at=analyzed_at,
        )

    def _extract_text(self, job_posting: Dict[str, str]) -> str:
        """Combine all job text for analysis."""
        parts = [
            job_posting.get("title", ""),
            job_posting.get("company", ""),
            job_posting.get("description", ""),
            job_posting.get("requirements", ""),
            job_posting.get("location", ""),
        ]
        return " ".join(parts)

    def quick_filter(self, job_text: str) -> bool:
        """
        Quick keyword-only filter (no LLM).

        Use this for initial filtering when processing many jobs.

        Args:
            job_text: Job text to check

        Returns:
            True if job passes keyword filter, False if rejected
        """
        return not self.keyword_filter.quick_reject(job_text)


def create_bouncer() -> Bouncer:
    """Create Bouncer from settings."""
    from config.settings import settings
    from core.llm_client import create_llm_client

    llm_client = create_llm_client()

    return Bouncer(
        llm_client=llm_client,
        conservative=settings.bouncer_conservative,
        confidence_threshold=settings.bouncer_confidence_threshold,
    )
