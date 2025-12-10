"""LLM-powered cover letter generation."""

from typing import Dict, Any, Optional
from dataclasses import dataclass
from enum import Enum


class CoverLetterVariant(Enum):
    """Types of cover letter variants."""

    STANDARD = "standard"  # Full cover letter (300-350 words)
    SHORT_PITCH = "short_pitch"  # Brief pitch (50-75 words)
    EMAIL = "email"  # Email intro (100-150 words)


@dataclass
class GeneratedCoverLetter:
    """Generated cover letter result."""

    content: str
    variant: CoverLetterVariant
    job_title: str
    company: str
    word_count: int


class CoverLetterGenerator:
    """Generate tailored cover letters using LLM."""

    SYSTEM_PROMPTS = {
        CoverLetterVariant.STANDARD: """You are an expert cover letter writer.
Write a compelling, personalized cover letter that:
- Opens with a hook showing genuine interest in the company
- Highlights 2-3 most relevant experiences from the resume
- Uses keywords from the job description naturally
- Shows personality without being unprofessional
- Keeps it between 300-350 words
- Ends with a clear call to action

Important notes:
- The candidate requires visa sponsorship - frame this positively as bringing international perspective
- Do NOT include placeholder text like [Your Name] - use actual candidate information
- Do NOT include date or addresses - just the letter body
- Start directly with the greeting (Dear Hiring Manager,)""",
        CoverLetterVariant.SHORT_PITCH: """You are an expert at writing concise professional pitches.
Write a brief 2-3 sentence pitch (50-75 words) for a job application that:
- Immediately states relevant qualifications
- Shows enthusiasm for the specific role
- Is suitable for "Why do you want to work here?" questions

Important: The candidate requires visa sponsorship - don't mention it unless asked.""",
        CoverLetterVariant.EMAIL: """You are an expert at writing professional outreach emails.
Write a concise email introduction (100-150 words) to a recruiter that:
- Has a compelling subject line suggestion
- Opens with a hook
- Briefly highlights most relevant experience
- Ends with a clear ask for a conversation
- Is professional but personable

Important: The candidate requires visa sponsorship - frame positively if mentioned.""",
    }

    def __init__(self, llm_client, parsed_resume: Dict[str, Any]):
        """
        Initialize the cover letter generator.

        Args:
            llm_client: LLM client for generation
            parsed_resume: Parsed resume data dictionary
        """
        self.llm = llm_client
        self.resume = parsed_resume

    def generate(
        self,
        job: Dict[str, str],
        variant: CoverLetterVariant = CoverLetterVariant.STANDARD,
    ) -> GeneratedCoverLetter:
        """
        Generate a cover letter for a job.

        Args:
            job: Job details (title, company, description, requirements)
            variant: Type of cover letter to generate

        Returns:
            GeneratedCoverLetter with content and metadata
        """
        prompt = self._build_prompt(job, variant)
        system_prompt = self.SYSTEM_PROMPTS[variant]

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt},
        ]

        content = self.llm.chat(
            messages=messages,
            temperature=0.7,
            max_tokens=1000 if variant == CoverLetterVariant.STANDARD else 500,
        )

        # Clean up the content
        content = self._clean_content(content)

        return GeneratedCoverLetter(
            content=content,
            variant=variant,
            job_title=job.get("title", ""),
            company=job.get("company", ""),
            word_count=len(content.split()),
        )

    async def generate_async(
        self,
        job: Dict[str, str],
        variant: CoverLetterVariant = CoverLetterVariant.STANDARD,
    ) -> GeneratedCoverLetter:
        """
        Async version of generate.

        Args:
            job: Job details (title, company, description, requirements)
            variant: Type of cover letter to generate

        Returns:
            GeneratedCoverLetter with content and metadata
        """
        prompt = self._build_prompt(job, variant)
        system_prompt = self.SYSTEM_PROMPTS[variant]

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt},
        ]

        content = await self.llm.chat_async(
            messages=messages,
            temperature=0.7,
            max_tokens=1000 if variant == CoverLetterVariant.STANDARD else 500,
        )

        content = self._clean_content(content)

        return GeneratedCoverLetter(
            content=content,
            variant=variant,
            job_title=job.get("title", ""),
            company=job.get("company", ""),
            word_count=len(content.split()),
        )

    def generate_all_variants(
        self, job: Dict[str, str]
    ) -> Dict[CoverLetterVariant, GeneratedCoverLetter]:
        """
        Generate all variants of cover letter for a job.

        Args:
            job: Job details

        Returns:
            Dict mapping variant to generated cover letter
        """
        return {
            variant: self.generate(job, variant) for variant in CoverLetterVariant
        }

    def _build_prompt(self, job: Dict[str, str], variant: CoverLetterVariant) -> str:
        """Build the prompt for cover letter generation."""
        # Get top experiences
        experiences = self.resume.get("experience", [])[:4]
        exp_text = "\n".join(
            f"- {exp.get('title', '')}: {exp.get('description', '')[:250]}..."
            for exp in experiences
        )

        # Get all skills
        all_skills = []
        for category, skills in self.resume.get("skills", {}).items():
            all_skills.extend(skills)

        # Get education
        education = self.resume.get("education", [{}])[0]
        edu_text = f"{education.get('degree', '')} from {education.get('institution', '')}"
        if education.get("gpa"):
            edu_text += f" (GPA: {education['gpa']})"

        variant_instruction = {
            CoverLetterVariant.STANDARD: "Write a full cover letter",
            CoverLetterVariant.SHORT_PITCH: "Write a brief 2-3 sentence pitch",
            CoverLetterVariant.EMAIL: "Write an email to a recruiter (include subject line)",
        }

        prompt = f"""{variant_instruction[variant]} for this job:

Job Title: {job.get('title', 'Unknown')}
Company: {job.get('company', 'Unknown')}

Job Description:
{job.get('description', '')[:2000]}

{f"Requirements: {job.get('requirements', '')[:500]}" if job.get('requirements') else ""}

---

Candidate Information:
Name: {self.resume.get('name', '')}
Email: {self.resume.get('email', '')}
Education: {edu_text}

Key Experience:
{exp_text}

Skills: {', '.join(all_skills[:20])}

Note: Candidate is an international student requiring visa sponsorship. Frame this positively as bringing diverse international perspective."""

        return prompt

    def _clean_content(self, content: str) -> str:
        """Clean up generated content."""
        # Remove any markdown formatting
        content = content.strip()

        # Remove common unwanted prefixes
        prefixes_to_remove = [
            "Here is the cover letter:",
            "Here's a cover letter:",
            "Cover Letter:",
            "---",
        ]
        for prefix in prefixes_to_remove:
            if content.lower().startswith(prefix.lower()):
                content = content[len(prefix) :].strip()

        return content


def create_cover_letter_generator(parsed_resume: Dict[str, Any]) -> CoverLetterGenerator:
    """Create cover letter generator from settings."""
    from core.llm_client import create_llm_client

    llm_client = create_llm_client()
    return CoverLetterGenerator(llm_client, parsed_resume)
