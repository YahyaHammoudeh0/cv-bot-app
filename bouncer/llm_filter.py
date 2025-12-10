"""LLM-based deep analysis for ambiguous visa eligibility cases."""

import json
import re
from typing import Dict, Any, Optional
from dataclasses import dataclass


def extract_json(text: str) -> Dict[str, Any]:
    """Extract JSON from text that might have extra content."""
    # Try direct parse first
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # Try to find JSON block in markdown
    json_match = re.search(r'```(?:json)?\s*([\s\S]*?)```', text)
    if json_match:
        try:
            return json.loads(json_match.group(1).strip())
        except json.JSONDecodeError:
            pass

    # Try to find JSON object in text
    json_match = re.search(r'\{[\s\S]*\}', text)
    if json_match:
        try:
            return json.loads(json_match.group(0))
        except json.JSONDecodeError:
            pass

    raise json.JSONDecodeError("No valid JSON found", text, 0)


@dataclass
class LLMFilterResult:
    """Result of LLM eligibility analysis."""

    eligible: bool
    confidence: float
    reason: str
    recommendation: str  # "apply", "skip", "review_manually"
    red_flags: list
    positive_signals: list
    raw_response: Dict[str, Any]


class LLMEligibilityFilter:
    """LLM-based deep analysis for visa eligibility AND CV fit."""

    SYSTEM_PROMPT = """You are an expert at analyzing job postings for international candidates.

## CANDIDATE PROFILE
- Location: Amman, Jordan
- Education: BS Computer Science, American University in Cairo (graduating 2026)
- Experience Level: Entry-level to Junior (internships + projects)

### Technical Skills:
- Languages: Python, C++, Rust, JavaScript/TypeScript, C#
- Frontend: React, Next.js, HTML/CSS, ShadCN UI
- Backend: Django, Nest.js, REST APIs, Supabase
- ML/AI: PyTorch, LLM integration (DeepSeek, GPT, Claude, Gemini), BAML
- Other: Unity game dev, OCR, MongoDB, SQLite, Docker

### Experience Highlights:
- AI tools development (assessment systems, chat systems)
- Full-stack marketplace apps (Next.js + Supabase + Capacitor)
- Backend internship (Django, CRM with AI lead scoring)
- AI research (LSTM anomaly detection, security)
- Game development internship (Unity, C#, save systems)

## EVALUATION CRITERIA

### 1. VISA ELIGIBILITY (must pass):
- Jobs in Jordan/Middle East: ELIGIBLE
- Jobs with visa sponsorship: ELIGIBLE
- Worldwide remote with no location restrictions: ELIGIBLE
- Jobs requiring citizenship/clearance: NOT ELIGIBLE
- Jobs saying "no sponsorship"/"must be authorized": NOT ELIGIBLE
- US/EU jobs without sponsorship mention: NOT ELIGIBLE (assume no sponsorship)

### 2. CV FIT (must pass if visa passes):
- GOOD FIT: Python, Django, JavaScript, React, Next.js, Rust, C++, Unity, ML/AI, Backend, Full-stack
- OKAY FIT: General Software Engineer, Developer roles
- BAD FIT: Senior roles (5+ years), Staff/Principal, specialized tech not in skills (Java, .NET, SAP, Salesforce, OutSystems, ServiceNow, Oracle, Dynamics 365, specialized finance/healthcare systems)

### 3. EXPERIENCE LEVEL:
- Entry-level, Junior, New Grad, Intern: ELIGIBLE
- Mid-level (2-3 years): ELIGIBLE (can stretch)
- Senior (5+ years required): NOT ELIGIBLE
- Staff/Principal/Lead: NOT ELIGIBLE

You MUST respond with valid JSON only:
{
    "eligible": true or false,
    "confidence": 0.0 to 1.0,
    "reason": "Brief explanation covering BOTH visa and CV fit",
    "recommendation": "apply" or "skip" or "review_manually",
    "red_flags": ["list of concerns"],
    "positive_signals": ["list of positive indicators"],
    "visa_eligible": true or false,
    "cv_fit_score": 0.0 to 1.0,
    "experience_match": true or false
}"""

    def __init__(self, llm_client):
        """
        Initialize the LLM filter.

        Args:
            llm_client: LLM client instance
        """
        self.llm = llm_client

    def analyze(self, job_posting: Dict[str, str]) -> LLMFilterResult:
        """
        Deep analysis of job eligibility.

        Args:
            job_posting: Dict with title, company, location, description, requirements

        Returns:
            LLMFilterResult with detailed analysis
        """
        job_text = self._format_job_text(job_posting)

        messages = [
            {"role": "system", "content": self.SYSTEM_PROMPT},
            {"role": "user", "content": f"Analyze this job posting:\n\n{job_text}"},
        ]

        try:
            response = self.llm.chat(
                messages=messages,
                json_mode=True,
                temperature=0.2,  # Low temperature for consistency
                max_tokens=500,
            )

            result = extract_json(response)

            return LLMFilterResult(
                eligible=result.get("eligible", False),
                confidence=float(result.get("confidence", 0.5)),
                reason=result.get("reason", "No reason provided"),
                recommendation=result.get("recommendation", "review_manually"),
                red_flags=result.get("red_flags", []),
                positive_signals=result.get("positive_signals", []),
                raw_response=result,
            )

        except json.JSONDecodeError as e:
            # If JSON parsing fails, return conservative result
            return LLMFilterResult(
                eligible=False,
                confidence=0.0,
                reason=f"Failed to parse LLM response: {str(e)[:100]}",
                recommendation="review_manually",
                red_flags=["LLM response parsing failed"],
                positive_signals=[],
                raw_response={"error": str(e), "raw": response[:500] if response else ""},
            )

        except Exception as e:
            # For any other error, return conservative result
            return LLMFilterResult(
                eligible=False,
                confidence=0.0,
                reason=f"LLM analysis failed: {str(e)}",
                recommendation="review_manually",
                red_flags=["LLM analysis error"],
                positive_signals=[],
                raw_response={"error": str(e)},
            )

    async def analyze_async(self, job_posting: Dict[str, str]) -> LLMFilterResult:
        """
        Async version of analyze.

        Args:
            job_posting: Dict with title, company, location, description, requirements

        Returns:
            LLMFilterResult with detailed analysis
        """
        job_text = self._format_job_text(job_posting)

        messages = [
            {"role": "system", "content": self.SYSTEM_PROMPT},
            {"role": "user", "content": f"Analyze this job posting:\n\n{job_text}"},
        ]

        try:
            response = await self.llm.chat_async(
                messages=messages,
                json_mode=True,
                temperature=0.2,
                max_tokens=500,
            )

            result = extract_json(response)

            return LLMFilterResult(
                eligible=result.get("eligible", False),
                confidence=float(result.get("confidence", 0.5)),
                reason=result.get("reason", "No reason provided"),
                recommendation=result.get("recommendation", "review_manually"),
                red_flags=result.get("red_flags", []),
                positive_signals=result.get("positive_signals", []),
                raw_response=result,
            )

        except json.JSONDecodeError as e:
            return LLMFilterResult(
                eligible=False,
                confidence=0.0,
                reason=f"Failed to parse LLM response: {str(e)[:100]}",
                recommendation="review_manually",
                red_flags=["LLM response parsing failed"],
                positive_signals=[],
                raw_response={"error": str(e)},
            )

        except Exception as e:
            return LLMFilterResult(
                eligible=False,
                confidence=0.0,
                reason=f"Async LLM analysis failed: {str(e)}",
                recommendation="review_manually",
                red_flags=["LLM analysis error"],
                positive_signals=[],
                raw_response={"error": str(e)},
            )

    def _format_job_text(self, job_posting: Dict[str, str]) -> str:
        """Format job posting for LLM analysis."""
        parts = [
            f"Title: {job_posting.get('title', 'Unknown')}",
            f"Company: {job_posting.get('company', 'Unknown')}",
            f"Location: {job_posting.get('location', 'Unknown')}",
            "",
            "Description:",
            job_posting.get("description", "No description provided"),
        ]

        if job_posting.get("requirements"):
            parts.extend(["", "Requirements:", job_posting["requirements"]])

        return "\n".join(parts)
