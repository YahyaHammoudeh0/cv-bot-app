"""Suggest job titles based on CV analysis."""

import json
import re
from typing import List, Dict, Any, Optional
from dataclasses import dataclass


@dataclass
class JobTitleSuggestion:
    """A suggested job title with relevance info."""

    title: str
    relevance_score: float  # 0-1
    matching_skills: List[str]
    reason: str


class JobSuggester:
    """Analyze CV and suggest relevant job search queries."""

    SYSTEM_PROMPT = """You are an expert career advisor. Suggest job titles for LinkedIn search.

STRICT RULES - Follow exactly:

1. ALWAYS use this format for EVERY suggestion:
   - First 4 titles: "Junior {Role}" variants
   - Next 4 titles: "Senior {Role}" variants
   - Last 2-4 titles: Base titles without prefix

2. NEVER use "Mid-level", "Associate", "Entry-level" - LinkedIn doesn't filter by these

3. Seniority based on years:
   - 0-3 years: Prioritize Junior titles first
   - 4-7 years: Mix of Junior and Senior
   - 8+ years: Prioritize Senior titles first

4. ALWAYS include these core roles with Junior/Senior prefix:
   - Software Engineer
   - Software Developer
   - Backend Developer (if backend skills)
   - Frontend Developer (if frontend skills)
   - Full Stack Developer (if both)

5. Keep titles SIMPLE and SEARCHABLE:
   - GOOD: "Junior Software Engineer", "Senior Backend Developer"
   - BAD: "Mid-Level Software Development Engineer II"

Return JSON array with exactly 10 titles:
[
    {"title": "Junior Software Engineer", "relevance_score": 0.95, "matching_skills": ["Python"], "reason": "Core role"},
    ...
]

Return ONLY valid JSON, no markdown."""

    def __init__(self, llm_client):
        """Initialize with LLM client."""
        self.llm = llm_client

    def suggest_from_resume(
        self,
        parsed_resume: Dict[str, Any],
        max_suggestions: int = 8,
    ) -> List[JobTitleSuggestion]:
        """
        Analyze resume and suggest job titles.

        Args:
            parsed_resume: Parsed resume dictionary
            max_suggestions: Maximum number of suggestions

        Returns:
            List of job title suggestions ordered by relevance
        """
        prompt = self._build_prompt(parsed_resume)

        messages = [
            {"role": "system", "content": self.SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ]

        try:
            response = self.llm.chat(
                messages=messages,
                json_mode=True,
                temperature=0.1,  # Low temperature for consistent results
                max_tokens=1000,
            )

            suggestions = self._parse_response(response)
            return suggestions[:max_suggestions]

        except Exception as e:
            # Fallback to rule-based suggestions
            return self._fallback_suggestions(parsed_resume)

    async def suggest_from_resume_async(
        self,
        parsed_resume: Dict[str, Any],
        max_suggestions: int = 8,
    ) -> List[JobTitleSuggestion]:
        """Async version of suggest_from_resume."""
        prompt = self._build_prompt(parsed_resume)

        messages = [
            {"role": "system", "content": self.SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ]

        try:
            response = await self.llm.chat_async(
                messages=messages,
                json_mode=True,
                temperature=0.1,  # Low temperature for consistent results
                max_tokens=1000,
            )

            suggestions = self._parse_response(response)
            return suggestions[:max_suggestions]

        except Exception as e:
            return self._fallback_suggestions(parsed_resume)

    def _build_prompt(self, resume: Dict[str, Any]) -> str:
        """Build prompt from resume data."""
        # Extract key info
        name = resume.get("name", "Candidate")

        # Education
        education = resume.get("education", [])
        edu_text = ""
        if education:
            edu = education[0]
            edu_text = f"{edu.get('degree', '')} from {edu.get('institution', '')}"
            if edu.get('date_range'):
                edu_text += f" ({edu['date_range']})"

        # Experience with years calculation
        experiences = resume.get("experience", [])
        exp_text = "\n".join([
            f"- {exp.get('title', '')} at {exp.get('organization', '')} ({exp.get('date_range', '')})"
            for exp in experiences
        ])

        # Estimate years of experience
        years_exp = self._estimate_years_experience(experiences)
        seniority = self._get_seniority_level(years_exp)

        # Skills
        all_skills = []
        for category, skills in resume.get("skills", {}).items():
            all_skills.extend(skills)
        skills_text = ", ".join(all_skills) if all_skills else "Not specified"

        # Projects
        projects = resume.get("projects", [])
        proj_text = "\n".join([
            f"- {proj.get('name', '')}: {', '.join(proj.get('technologies', []))}"
            for proj in projects[:5]
        ])

        return f"""Analyze this resume and suggest job titles:

**Education:**
{edu_text}

**Experience ({len(experiences)} positions, ~{years_exp} years total):**
{exp_text if exp_text else "No formal work experience listed"}

**Technical Skills:**
{skills_text}

**Projects:**
{proj_text if proj_text else "No projects listed"}

**Estimated Seniority Level:** {seniority}

Based on this profile, suggest 8-12 relevant job titles for LinkedIn searches.
Include appropriate seniority prefixes ({seniority}-level titles) as well as base titles.
For example: "Junior Software Engineer", "Software Engineer", etc."""

    def _estimate_years_experience(self, experiences: List[Dict]) -> int:
        """Estimate total years of experience from work history."""
        import re
        from datetime import datetime

        total_years = 0

        for exp in experiences:
            date_range = exp.get("date_range", "")
            if not date_range:
                continue

            # Try to extract years
            years = re.findall(r'20\d{2}|19\d{2}', date_range)
            if len(years) >= 2:
                try:
                    start = int(years[0])
                    end = int(years[-1])
                    total_years += max(0, end - start)
                except:
                    pass
            elif "present" in date_range.lower() and years:
                try:
                    start = int(years[0])
                    total_years += max(0, datetime.now().year - start)
                except:
                    pass

        return min(total_years, 30)  # Cap at 30 years

    def _get_seniority_level(self, years: int) -> str:
        """Get seniority level based on years of experience."""
        if years <= 1:
            return "Entry-level/Junior"
        elif years <= 3:
            return "Junior/Mid-level"
        elif years <= 5:
            return "Mid-level"
        elif years <= 8:
            return "Senior"
        else:
            return "Staff/Principal"

    def _parse_response(self, response: str) -> List[JobTitleSuggestion]:
        """Parse LLM response into suggestions."""
        try:
            # Try direct JSON parse
            data = json.loads(response)
        except json.JSONDecodeError:
            # Try to extract JSON from response
            json_match = re.search(r'\[[\s\S]*\]', response)
            if json_match:
                data = json.loads(json_match.group(0))
            else:
                return []

        suggestions = []
        for item in data:
            suggestions.append(JobTitleSuggestion(
                title=item.get("title", ""),
                relevance_score=float(item.get("relevance_score", 0.5)),
                matching_skills=item.get("matching_skills", []),
                reason=item.get("reason", ""),
            ))

        # Sort by relevance
        suggestions.sort(key=lambda x: x.relevance_score, reverse=True)
        return suggestions

    def _fallback_suggestions(self, resume: Dict[str, Any]) -> List[JobTitleSuggestion]:
        """Generate suggestions without LLM based on skills."""
        suggestions = []
        all_skills = []
        for skills in resume.get("skills", {}).values():
            all_skills.extend([s.lower() for s in skills])

        # Calculate seniority
        experiences = resume.get("experience", [])
        years_exp = self._estimate_years_experience(experiences)
        seniority_prefix = self._get_seniority_prefix(years_exp)

        # Rule-based mapping
        skill_to_titles = {
            "python": ["Python Developer", "Backend Developer"],
            "django": ["Django Developer", "Python Backend Developer"],
            "react": ["Frontend Developer", "React Developer"],
            "next.js": ["Full Stack Developer", "Next.js Developer"],
            "rust": ["Rust Developer", "Systems Engineer"],
            "c++": ["C++ Developer", "Software Engineer"],
            "pytorch": ["Machine Learning Engineer", "AI Engineer"],
            "unity": ["Game Developer", "Unity Developer"],
            "docker": ["DevOps Engineer", "Platform Engineer"],
            "aws": ["Cloud Engineer", "DevOps Engineer"],
            "kubernetes": ["Platform Engineer", "DevOps Engineer"],
            "tensorflow": ["Machine Learning Engineer", "Data Scientist"],
            "java": ["Java Developer", "Backend Developer"],
            "javascript": ["JavaScript Developer", "Full Stack Developer"],
            "typescript": ["TypeScript Developer", "Frontend Developer"],
        }

        seen_titles = set()
        for skill in all_skills:
            skill_lower = skill.lower()
            for key, titles in skill_to_titles.items():
                if key in skill_lower:
                    for title in titles:
                        # Add with seniority prefix
                        if seniority_prefix:
                            seniority_title = f"{seniority_prefix} {title}"
                            if seniority_title not in seen_titles:
                                seen_titles.add(seniority_title)
                                suggestions.append(JobTitleSuggestion(
                                    title=seniority_title,
                                    relevance_score=0.75,
                                    matching_skills=[skill],
                                    reason=f"Based on {skill} skill + {years_exp}yr experience",
                                ))
                        # Also add base title
                        if title not in seen_titles:
                            seen_titles.add(title)
                            suggestions.append(JobTitleSuggestion(
                                title=title,
                                relevance_score=0.7,
                                matching_skills=[skill],
                                reason=f"Based on {skill} skill",
                            ))

        # Add generic titles with seniority
        generic_titles = ["Software Engineer", "Software Developer"]
        for title in generic_titles:
            if seniority_prefix:
                seniority_title = f"{seniority_prefix} {title}"
                if seniority_title not in seen_titles:
                    seen_titles.add(seniority_title)
                    suggestions.append(JobTitleSuggestion(seniority_title, 0.8, [], f"{seniority_prefix}-level role"))
            if title not in seen_titles:
                seen_titles.add(title)
                suggestions.append(JobTitleSuggestion(title, 0.75, [], "Universal tech role"))

        return suggestions[:12]

    def _get_seniority_prefix(self, years: int) -> str:
        """Get seniority prefix for job titles."""
        if years <= 1:
            return "Junior"
        elif years <= 3:
            return ""  # No prefix for early mid-level
        elif years <= 5:
            return ""  # No prefix
        elif years <= 8:
            return "Senior"
        else:
            return "Staff"


def suggest_job_titles(parsed_resume: Dict[str, Any]) -> List[JobTitleSuggestion]:
    """Convenience function to suggest job titles."""
    from core.llm_client import create_llm_client

    llm = create_llm_client()
    suggester = JobSuggester(llm)
    return suggester.suggest_from_resume(parsed_resume)


# CLI test
if __name__ == "__main__":
    import sys
    from resume.latex_parser import parse_resume

    resume_path = sys.argv[1] if len(sys.argv) > 1 else "data/resume_faangpath.tex"

    print(f"Parsing resume: {resume_path}")
    resume = parse_resume(resume_path)

    print(f"\nAnalyzing CV for: {resume.name}")
    print("=" * 50)

    suggestions = suggest_job_titles(resume.to_dict())

    print(f"\nSuggested Job Titles ({len(suggestions)}):\n")
    for i, s in enumerate(suggestions, 1):
        print(f"{i}. {s.title}")
        print(f"   Relevance: {s.relevance_score:.0%}")
        print(f"   Skills: {', '.join(s.matching_skills[:5])}")
        print(f"   Reason: {s.reason}")
        print()
