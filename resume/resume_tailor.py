"""Tailor resume content based on job requirements."""

from typing import List, Dict, Optional
from dataclasses import dataclass


@dataclass
class TailoredResume:
    """Resume sections tailored for a specific job."""

    original_latex: str
    tailored_latex: str
    highlighted_skills: List[str]
    reordered_experience: List[str]
    relevance_score: float
    modifications: List[str]


class ResumeTailor:
    """Modify resume sections based on job requirements."""

    def __init__(self, llm_client, original_latex: str, parsed_resume: dict):
        """
        Initialize the resume tailor.

        Args:
            llm_client: LLM client for generating modifications
            original_latex: Original LaTeX resume content
            parsed_resume: Parsed resume data dictionary
        """
        self.llm = llm_client
        self.original = original_latex
        self.parsed = parsed_resume

    def tailor_for_job(
        self,
        job_title: str,
        job_description: str,
        requirements: List[str],
    ) -> TailoredResume:
        """
        Create job-tailored version of resume.

        Args:
            job_title: Title of the job
            job_description: Full job description
            requirements: List of job requirements

        Returns:
            TailoredResume with modifications
        """
        modified = self.original
        modifications = []

        # Calculate relevance scores for experience
        scored_exp = self._score_experience(requirements)

        # Reorder experience based on relevance
        if scored_exp:
            modified, exp_mod = self._reorder_experience(modified, scored_exp)
            if exp_mod:
                modifications.append(exp_mod)

        # Highlight matching skills
        matching_skills = self._find_matching_skills(requirements)
        if matching_skills:
            modified, skills_mod = self._highlight_skills(modified, matching_skills)
            if skills_mod:
                modifications.append(skills_mod)

        # Calculate overall relevance score
        relevance_score = self._calculate_relevance(requirements)

        return TailoredResume(
            original_latex=self.original,
            tailored_latex=modified,
            highlighted_skills=matching_skills,
            reordered_experience=[exp["title"] for exp, _ in scored_exp[:3]],
            relevance_score=relevance_score,
            modifications=modifications,
        )

    def _score_experience(
        self, requirements: List[str]
    ) -> List[tuple[dict, float]]:
        """Score each experience entry by relevance to requirements."""
        scored = []

        for exp in self.parsed.get("experience", []):
            score = self._relevance_score(
                exp.get("description", "") + " " + exp.get("title", ""),
                requirements,
            )
            scored.append((exp, score))

        # Sort by score (highest first)
        scored.sort(reverse=True, key=lambda x: x[1])
        return scored

    def _relevance_score(self, text: str, requirements: List[str]) -> float:
        """Calculate relevance score based on keyword matching."""
        if not text or not requirements:
            return 0.0

        text_lower = text.lower()
        score = 0
        total_words = 0

        for req in requirements:
            for word in req.lower().split():
                if len(word) > 3:  # Skip short words
                    total_words += 1
                    if word in text_lower:
                        score += 1

        return score / max(total_words, 1)

    def _find_matching_skills(self, requirements: List[str]) -> List[str]:
        """Find skills that match job requirements."""
        matching = []
        req_text = " ".join(requirements).lower()

        all_skills = []
        for category_skills in self.parsed.get("skills", {}).values():
            all_skills.extend(category_skills)

        for skill in all_skills:
            if skill.lower() in req_text:
                matching.append(skill)

        return list(set(matching))

    def _reorder_experience(
        self, latex: str, scored_exp: List[tuple[dict, float]]
    ) -> tuple[str, Optional[str]]:
        """
        Reorder experience entries by relevance.

        Note: This is a simplified version that doesn't actually modify
        the LaTeX. For full implementation, we'd need to reconstruct
        the experience section with entries in new order.
        """
        if not scored_exp:
            return latex, None

        # For now, just note which experiences are most relevant
        top_exp = [exp["title"] for exp, score in scored_exp[:3] if score > 0]
        if top_exp:
            return latex, f"Most relevant experiences: {', '.join(top_exp)}"

        return latex, None

    def _highlight_skills(
        self, latex: str, matching_skills: List[str]
    ) -> tuple[str, Optional[str]]:
        """
        Highlight skills that match job requirements.

        Note: This could modify the skills section to put matching
        skills first. For now, just returns the list.
        """
        if matching_skills:
            return latex, f"Matching skills: {', '.join(matching_skills)}"
        return latex, None

    def _calculate_relevance(self, requirements: List[str]) -> float:
        """Calculate overall resume relevance to job."""
        # Combine all resume text
        all_text = []

        for exp in self.parsed.get("experience", []):
            all_text.append(exp.get("description", ""))
            all_text.append(exp.get("title", ""))

        for proj in self.parsed.get("projects", []):
            all_text.append(proj.get("description", ""))
            all_text.append(proj.get("name", ""))

        for skills in self.parsed.get("skills", {}).values():
            all_text.extend(skills)

        combined = " ".join(all_text)
        return self._relevance_score(combined, requirements)

    async def tailor_with_llm(
        self,
        job_title: str,
        job_description: str,
        requirements: List[str],
    ) -> TailoredResume:
        """
        Use LLM to intelligently tailor resume content.

        This method uses the LLM to:
        1. Identify most relevant experiences
        2. Suggest which bullet points to emphasize
        3. Recommend skill ordering
        """
        # First do basic tailoring
        basic_result = self.tailor_for_job(job_title, job_description, requirements)

        # Use LLM to get intelligent suggestions
        prompt = f"""Analyze this resume for the job "{job_title}".

Job Requirements:
{chr(10).join(f"- {req}" for req in requirements[:10])}

Resume Experience:
{chr(10).join(f"- {exp['title']}: {exp['description'][:200]}..." for exp in self.parsed.get('experience', [])[:5])}

Resume Skills:
{', '.join(skill for skills in self.parsed.get('skills', {}).values() for skill in skills)}

Respond with JSON:
{{
    "most_relevant_experiences": ["experience title 1", "experience title 2"],
    "skills_to_highlight": ["skill1", "skill2"],
    "relevance_score": 0.0 to 1.0,
    "suggestions": ["suggestion 1", "suggestion 2"]
}}
"""

        try:
            response = await self.llm.chat_async(
                messages=[{"role": "user", "content": prompt}],
                json_mode=True,
                temperature=0.3,
            )

            import json

            llm_suggestions = json.loads(response)

            # Enhance the basic result with LLM suggestions
            if "most_relevant_experiences" in llm_suggestions:
                basic_result.reordered_experience = llm_suggestions[
                    "most_relevant_experiences"
                ]

            if "skills_to_highlight" in llm_suggestions:
                basic_result.highlighted_skills = llm_suggestions["skills_to_highlight"]

            if "relevance_score" in llm_suggestions:
                basic_result.relevance_score = float(llm_suggestions["relevance_score"])

            if "suggestions" in llm_suggestions:
                basic_result.modifications.extend(llm_suggestions["suggestions"])

        except Exception as e:
            # If LLM call fails, return basic result
            basic_result.modifications.append(f"LLM enhancement failed: {str(e)}")

        return basic_result
