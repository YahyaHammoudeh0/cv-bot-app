"""Parse PDF resumes and convert to structured data."""

import re
from typing import Dict, List, Any, Optional
from dataclasses import dataclass, field


@dataclass
class ParsedResume:
    """Structured resume data."""
    name: str = ""
    email: str = ""
    phone: str = ""
    linkedin: str = ""
    github: str = ""
    location: str = ""
    summary: str = ""
    education: List[Dict[str, str]] = field(default_factory=list)
    experience: List[Dict[str, Any]] = field(default_factory=list)
    projects: List[Dict[str, Any]] = field(default_factory=list)
    skills: Dict[str, List[str]] = field(default_factory=dict)
    certifications: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "email": self.email,
            "phone": self.phone,
            "linkedin": self.linkedin,
            "github": self.github,
            "location": self.location,
            "summary": self.summary,
            "education": self.education,
            "experience": self.experience,
            "projects": self.projects,
            "skills": self.skills,
            "certifications": self.certifications,
        }


class PDFResumeParser:
    """Parse PDF resumes into structured data."""

    # Section headers to detect
    SECTION_PATTERNS = {
        "education": r"(?i)^(education|academic|qualifications?|degrees?)",
        "experience": r"(?i)^(experience|employment|work\s*history|professional\s*experience|career)",
        "skills": r"(?i)^(skills?|technical\s*skills?|competenc|technologies|expertise)",
        "projects": r"(?i)^(projects?|personal\s*projects?|portfolio)",
        "certifications": r"(?i)^(certifications?|certificates?|licenses?|credentials?)",
        "summary": r"(?i)^(summary|objective|profile|about\s*me|professional\s*summary)",
    }

    def __init__(self):
        self.resume = ParsedResume()

    def parse(self, pdf_path: str) -> ParsedResume:
        """Parse a PDF file into structured resume data."""
        import fitz  # PyMuPDF

        doc = fitz.open(pdf_path)
        full_text = ""

        for page in doc:
            full_text += page.get_text()

        doc.close()

        # Clean the text
        lines = [line.strip() for line in full_text.split("\n") if line.strip()]
        lines = self._merge_hyphenated_linebreaks(lines)

        # Extract contact info from first few lines
        self._extract_contact_info(lines[:10])

        # Split into sections
        sections = self._split_into_sections(lines)

        # Parse each section
        for section_type, section_lines in sections.items():
            if section_type == "education":
                self._parse_education(section_lines)
            elif section_type == "experience":
                self._parse_experience(section_lines)
            elif section_type == "skills":
                self._parse_skills(section_lines)
            elif section_type == "projects":
                self._parse_projects(section_lines)
            elif section_type == "certifications":
                self._parse_certifications(section_lines)
            elif section_type == "summary":
                self._parse_summary(section_lines)

        return self.resume

    def _merge_hyphenated_linebreaks(self, lines: List[str]) -> List[str]:
        """
        Merge PDF-extracted linebreak hyphenation artifacts.

        Example:
            ["im-", "proving catalogue consistency."] -> ["improving catalogue consistency."]
        """
        merged: List[str] = []
        i = 0
        while i < len(lines):
            line = lines[i]
            if (
                line.endswith("-")
                and len(line) >= 2
                and i + 1 < len(lines)
            ):
                nxt = lines[i + 1]
                if nxt and nxt[0].islower() and re.search(r"[A-Za-z]-$", line):
                    merged.append(line[:-1] + nxt)
                    i += 2
                    continue
            merged.append(line)
            i += 1
        return merged

    def _is_continuation_fragment(self, line: str) -> bool:
        """Heuristic: does this line look like it continues a previous bullet?"""
        if not line:
            return False
        first = line[0]
        if first.islower() or first in ",;:)]}":
            return True
        lowered = line.lower()
        return lowered.startswith(("and ", "or ", "with ", "to ", "for ", "in ", "on "))

    def _append_bullet_fragment(self, current: str, fragment: str) -> str:
        """Append a line fragment to an in-progress bullet, handling hyphen joins."""
        if not current:
            return fragment
        if current.endswith("-") and fragment and fragment[0].islower():
            return current[:-1] + fragment
        return f"{current} {fragment}".strip()

    def _extract_contact_info(self, lines: List[str]):
        """Extract name, email, phone, etc from header lines."""
        email_pattern = r"[\w\.-]+@[\w\.-]+\.\w+"
        phone_pattern = r"[\+]?[\d\s\-\(\)]{10,}"
        linkedin_pattern = r"linkedin\.com/in/[\w\-]+"
        github_pattern = r"github\.com/[\w\-]+"

        for i, line in enumerate(lines):
            # First non-contact line is likely the name
            if i == 0 and not re.search(email_pattern, line) and not re.search(phone_pattern, line):
                self.resume.name = line

            # Email
            email_match = re.search(email_pattern, line)
            if email_match:
                self.resume.email = email_match.group()

            # Phone
            phone_match = re.search(phone_pattern, line)
            if phone_match and not self.resume.phone:
                self.resume.phone = phone_match.group().strip()

            # LinkedIn
            linkedin_match = re.search(linkedin_pattern, line, re.IGNORECASE)
            if linkedin_match:
                self.resume.linkedin = linkedin_match.group()

            # GitHub
            github_match = re.search(github_pattern, line, re.IGNORECASE)
            if github_match:
                self.resume.github = github_match.group()

    def _split_into_sections(self, lines: List[str]) -> Dict[str, List[str]]:
        """Split lines into sections based on headers."""
        sections = {}
        current_section = None
        current_lines = []

        for line in lines:
            # Check if this line is a section header
            section_found = None
            for section_type, pattern in self.SECTION_PATTERNS.items():
                if re.match(pattern, line):
                    section_found = section_type
                    break

            if section_found:
                # Save previous section
                if current_section:
                    sections[current_section] = current_lines
                current_section = section_found
                current_lines = []
            elif current_section:
                current_lines.append(line)

        # Save last section
        if current_section:
            sections[current_section] = current_lines

        return sections

    def _parse_education(self, lines: List[str]):
        """Parse education section."""
        # Look for degree, institution, dates
        degree_patterns = [
            r"(?i)(bachelor|master|ph\.?d|b\.?s\.?|m\.?s\.?|b\.?a\.?|m\.?a\.?|mba)",
        ]
        date_pattern = r"((?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[\w]*\.?\s*\d{4}|\d{4})"

        current_edu = {}

        for line in lines:
            # Check for degree
            for pattern in degree_patterns:
                if re.search(pattern, line):
                    if current_edu:
                        self.resume.education.append(current_edu)
                    current_edu = {"degree": line}
                    break

            # Check for dates
            dates = re.findall(date_pattern, line)
            if dates and current_edu:
                current_edu["date_range"] = " - ".join(dates[:2])

            # If we have a degree, next line might be institution
            if current_edu and "institution" not in current_edu and "degree" in current_edu:
                if line != current_edu["degree"]:
                    current_edu["institution"] = line

        if current_edu:
            self.resume.education.append(current_edu)

    def _parse_experience(self, lines: List[str]):
        """Parse work experience section."""
        date_pattern = r"((?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[\w]*\.?\s*\d{4}|\d{4}|Present)"

        current_exp = None
        bullet_points: List[str] = []
        current_bullet: Optional[str] = None

        def flush_bullet():
            nonlocal current_bullet
            if current_bullet:
                cleaned = re.sub(r"\s+", " ", current_bullet).strip()
                if cleaned:
                    bullet_points.append(cleaned)
            current_bullet = None

        for line in lines:
            # Check if line contains dates (likely a job header)
            dates = re.findall(date_pattern, line)

            if dates and len(dates) >= 1:
                # Save previous experience
                if current_exp:
                    flush_bullet()
                    current_exp["bullets"] = bullet_points
                    self.resume.experience.append(current_exp)

                current_exp = {
                    "title": line.split("|")[0].strip() if "|" in line else line,
                    "date_range": " - ".join(dates[:2]),
                    "organization": "",
                    "description": "",
                }
                bullet_points = []
                current_bullet = None
            elif current_exp:
                # Bullet point or company name
                if line.startswith(("•", "-", "*", "○")):
                    candidate = line.lstrip("•-*○ ").strip()
                    if (
                        current_bullet is not None
                        and candidate
                        and (self._is_continuation_fragment(candidate) or not re.search(r"[.!?]$", current_bullet))
                    ):
                        current_bullet = self._append_bullet_fragment(current_bullet, candidate)
                    else:
                        flush_bullet()
                        current_bullet = candidate
                elif not current_exp.get("organization"):
                    current_exp["organization"] = line
                else:
                    fragment = line.strip()
                    if not fragment:
                        continue

                    if current_bullet is None:
                        current_bullet = fragment
                    else:
                        if self._is_continuation_fragment(fragment) or not re.search(r"[.!?]$", current_bullet):
                            current_bullet = self._append_bullet_fragment(current_bullet, fragment)
                        else:
                            flush_bullet()
                            current_bullet = fragment

        # Save last experience
        if current_exp:
            flush_bullet()
            current_exp["bullets"] = bullet_points
            current_exp["description"] = " ".join(bullet_points)
            self.resume.experience.append(current_exp)

    def _parse_skills(self, lines: List[str]):
        """Parse skills section."""
        all_skills = []

        for line in lines:
            # Split by common delimiters
            skills = re.split(r"[,;•|\n]", line)
            for skill in skills:
                skill = skill.strip()
                if skill and len(skill) > 1:
                    all_skills.append(skill)

        # Categorize skills
        programming_keywords = ["python", "java", "c++", "c#", "javascript", "typescript", "rust", "go", "ruby", "php"]
        framework_keywords = ["react", "angular", "vue", "django", "flask", "spring", "node", "express"]
        tool_keywords = ["git", "docker", "kubernetes", "aws", "azure", "gcp", "jenkins", "ci/cd"]

        programming = []
        frameworks = []
        tools = []
        other = []

        for skill in all_skills:
            skill_lower = skill.lower()
            if any(kw in skill_lower for kw in programming_keywords):
                programming.append(skill)
            elif any(kw in skill_lower for kw in framework_keywords):
                frameworks.append(skill)
            elif any(kw in skill_lower for kw in tool_keywords):
                tools.append(skill)
            else:
                other.append(skill)

        if programming:
            self.resume.skills["Programming Languages"] = programming
        if frameworks:
            self.resume.skills["Frameworks"] = frameworks
        if tools:
            self.resume.skills["Tools"] = tools
        if other:
            self.resume.skills["Other"] = other

    def _parse_projects(self, lines: List[str]):
        """Parse projects section."""
        current_project = None

        for line in lines:
            # Project names are usually short, non-bullet lines
            if not line.startswith(("•", "-", "*")) and len(line) < 100:
                if current_project:
                    self.resume.projects.append(current_project)
                current_project = {
                    "name": line,
                    "description": "",
                    "technologies": [],
                }
            elif current_project:
                # Look for technologies
                tech_match = re.search(r"(?i)(technologies?|tech\s*stack|built\s*with|using):?\s*(.+)", line)
                if tech_match:
                    techs = re.split(r"[,;]", tech_match.group(2))
                    current_project["technologies"] = [t.strip() for t in techs if t.strip()]
                else:
                    current_project["description"] += " " + line.lstrip("•-* ")

        if current_project:
            self.resume.projects.append(current_project)

    def _parse_certifications(self, lines: List[str]):
        """Parse certifications section."""
        for line in lines:
            if line and len(line) > 3:
                self.resume.certifications.append(line.lstrip("•-* "))

    def _parse_summary(self, lines: List[str]):
        """Parse summary/objective section."""
        self.resume.summary = " ".join(lines)


def parse_pdf_resume(pdf_path: str) -> ParsedResume:
    """Convenience function to parse a PDF resume."""
    parser = PDFResumeParser()
    return parser.parse(pdf_path)
