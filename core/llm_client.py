"""OpenRouter/DeepSeek LLM client wrapper."""

import asyncio
import json
import time
from typing import List, Dict, Any, Optional
from openai import OpenAI, AsyncOpenAI


class LLMClient:
    """Wrapper for DeepSeek V3.2 via OpenRouter API."""

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://openrouter.ai/api/v1",
        model: str = "deepseek/deepseek-v3.2",
    ):
        """
        Initialize the LLM client.

        Args:
            api_key: OpenRouter API key
            base_url: API base URL
            model: Model identifier
        """
        self.model = model
        self.default_headers = {
            "HTTP-Referer": "https://cv-bot.local",
            "X-Title": "CV Bot",
        }

        # Sync client
        self.client = OpenAI(
            api_key=api_key,
            base_url=base_url,
            default_headers=self.default_headers,
        )

        # Async client
        self.async_client = AsyncOpenAI(
            api_key=api_key,
            base_url=base_url,
            default_headers=self.default_headers,
        )

    @staticmethod
    def _extract_content(response) -> str:
        choices = getattr(response, "choices", None)
        if not choices:
            raise RuntimeError("LLM returned empty choices")
        message = getattr(choices[0], "message", None)
        content = getattr(message, "content", None) if message is not None else None
        if not content:
            raise RuntimeError("LLM returned empty content")
        return content

    def chat(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.7,
        max_tokens: int = 2000,
        json_mode: bool = False,
        max_retries: int = 2,
    ) -> str:
        """
        Send chat completion request (synchronous).

        Args:
            messages: List of message dicts with 'role' and 'content'
            temperature: Sampling temperature (0-2)
            max_tokens: Maximum tokens in response
            json_mode: If True, request JSON formatted response

        Returns:
            Response content string
        """
        kwargs = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }

        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}

        last_exc: Optional[Exception] = None
        for attempt in range(max_retries + 1):
            try:
                response = self.client.chat.completions.create(**kwargs)
                return self._extract_content(response)
            except Exception as exc:  # pylint: disable=broad-except
                last_exc = exc
                if attempt >= max_retries:
                    raise
                time.sleep(min(2 ** attempt, 8))

        raise last_exc  # pragma: no cover

    async def chat_async(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.7,
        max_tokens: int = 2000,
        json_mode: bool = False,
        max_retries: int = 2,
    ) -> str:
        """
        Send chat completion request (asynchronous).

        Args:
            messages: List of message dicts with 'role' and 'content'
            temperature: Sampling temperature (0-2)
            max_tokens: Maximum tokens in response
            json_mode: If True, request JSON formatted response

        Returns:
            Response content string
        """
        kwargs = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }

        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}

        last_exc: Optional[Exception] = None
        for attempt in range(max_retries + 1):
            try:
                response = await self.async_client.chat.completions.create(**kwargs)
                return self._extract_content(response)
            except Exception as exc:  # pylint: disable=broad-except
                last_exc = exc
                if attempt >= max_retries:
                    raise
                await asyncio.sleep(min(2 ** attempt, 8))

        raise last_exc  # pragma: no cover

    def analyze_job_eligibility(self, job_description: str) -> Dict[str, Any]:
        """
        Analyze job posting for visa sponsorship eligibility.

        Args:
            job_description: Full job description text

        Returns:
            Dict with eligibility analysis
        """
        system_prompt = """You are an expert at analyzing job postings for international candidates requiring visa sponsorship.

Context: The candidate is based in Jordan, graduating in 2026 from The American University in Cairo. They are seeking:
1. Jobs in Jordan (no visa needed - already there)
2. Jobs with visa sponsorship (H1B, J1, etc.) for US/other countries
3. Fully remote positions that don't require local work authorization

IMPORTANT RULES:
- Jobs in Jordan/Middle East: ELIGIBLE (candidate can work locally)
- Jobs explicitly offering visa sponsorship: ELIGIBLE
- Worldwide remote jobs with no location restrictions: ELIGIBLE
- Jobs in US/EU without sponsorship mention: NOT ELIGIBLE (assume no sponsorship)
- Jobs requiring citizenship/security clearance: NOT ELIGIBLE
- Jobs saying "no sponsorship" or "must be authorized to work": NOT ELIGIBLE

Be CONSERVATIVE - if a job is in a foreign country (US, EU, etc.) and doesn't explicitly mention visa sponsorship, assume they DON'T sponsor and reject it.

You MUST respond with valid JSON only:
{
    "eligible": true or false,
    "confidence": 0.0 to 1.0,
    "reason": "Brief explanation",
    "recommendation": "apply" or "skip" or "review_manually",
    "red_flags": ["list of concerns"],
    "positive_signals": ["list of positive indicators"]
}"""

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"Analyze this job posting:\n\n{job_description}"},
        ]

        result = self.chat(messages, json_mode=True, temperature=0.2)
        return json.loads(result)

    def generate_cover_letter(
        self,
        job: Dict[str, str],
        resume: Dict[str, Any],
        variant: str = "standard",
    ) -> str:
        """
        Generate a tailored cover letter.

        Args:
            job: Job details (title, company, description)
            resume: Parsed resume data
            variant: "standard", "short_pitch", or "email"

        Returns:
            Generated cover letter text
        """
        if variant == "short_pitch":
            max_words = "50-75"
            instruction = "Write a brief 2-3 sentence pitch"
        elif variant == "email":
            max_words = "100-150"
            instruction = "Write a concise email introduction to a recruiter"
        else:
            max_words = "300-350"
            instruction = "Write a compelling cover letter"

        system_prompt = f"""You are an expert cover letter writer.
{instruction} that:
- Opens with a hook showing genuine interest in the company
- Highlights 2-3 most relevant experiences from the resume
- Uses keywords from the job description naturally
- Shows personality without being unprofessional
- Addresses visa sponsorship positively (international perspective)
- Keeps it under {max_words} words
- Ends with a clear call to action

Do NOT include placeholder text like [Your Name] - use the actual candidate information provided."""

        # Get top experiences
        top_exp = resume.get("experience", [])[:3]
        exp_summary = "\n".join(
            f"- {exp.get('title', '')}: {exp.get('description', '')[:200]}..."
            for exp in top_exp
        )

        # Get matching skills
        all_skills = []
        for skills in resume.get("skills", {}).values():
            all_skills.extend(skills)

        prompt = f"""Write a {variant} cover letter for:

Job Title: {job.get('title', '')}
Company: {job.get('company', '')}
Job Description: {job.get('description', '')[:1500]}

Candidate:
- Name: {resume.get('name', '')}
- Email: {resume.get('email', '')}
- Education: {resume.get('education', [{}])[0].get('degree', '')} from {resume.get('education', [{}])[0].get('institution', '')}

Key Experience:
{exp_summary}

Skills: {', '.join(all_skills[:15])}

Note: Candidate requires visa sponsorship - frame this positively as bringing international perspective and diverse background."""

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt},
        ]

        return self.chat(messages, temperature=0.7, max_tokens=1000)

    def extract_job_requirements(self, job_description: str) -> List[str]:
        """
        Extract key requirements from a job description.

        Args:
            job_description: Full job description

        Returns:
            List of extracted requirements
        """
        system_prompt = """Extract the key requirements from this job posting.
Focus on:
- Required skills and technologies
- Years of experience needed
- Education requirements
- Soft skills mentioned
- Any deal-breakers (citizenship, clearance, etc.)

Return JSON:
{
    "requirements": ["requirement 1", "requirement 2", ...],
    "nice_to_have": ["optional skill 1", ...],
    "deal_breakers": ["citizenship required", ...]
}"""

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": job_description},
        ]

        result = self.chat(messages, json_mode=True, temperature=0.3)
        parsed = json.loads(result)
        return parsed.get("requirements", [])


def create_llm_client() -> LLMClient:
    """Create LLM client from settings."""
    from config.settings import settings

    return LLMClient(
        api_key=settings.openrouter_api_key,
        base_url=settings.openrouter_base_url,
        model=settings.llm_model,
    )
