"""Parse LaTeX resume into structured data."""

import re
import json
from dataclasses import dataclass, field, asdict
from typing import List, Dict, Optional
from pathlib import Path


@dataclass
class Experience:
    """Work experience entry."""

    title: str
    organization: str
    date_range: str
    description: str
    skills_mentioned: List[str] = field(default_factory=list)


@dataclass
class Education:
    """Education entry."""

    degree: str
    institution: str
    date_range: str
    gpa: Optional[str] = None
    details: List[str] = field(default_factory=list)


@dataclass
class Project:
    """Academic/personal project entry."""

    name: str
    description: str
    technologies: List[str] = field(default_factory=list)


@dataclass
class ParsedResume:
    """Complete parsed resume data."""

    name: str
    email: str
    phone: str
    address: str
    linkedin: str
    education: List[Education]
    experience: List[Experience]
    projects: List[Project]
    skills: Dict[str, List[str]]

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return {
            "name": self.name,
            "email": self.email,
            "phone": self.phone,
            "address": self.address,
            "linkedin": self.linkedin,
            "education": [asdict(e) for e in self.education],
            "experience": [asdict(e) for e in self.experience],
            "projects": [asdict(p) for p in self.projects],
            "skills": self.skills,
        }

    def to_json(self, indent: int = 2) -> str:
        """Convert to JSON string."""
        return json.dumps(self.to_dict(), indent=indent)

    def save_json(self, path: str) -> None:
        """Save parsed resume to JSON file."""
        with open(path, "w") as f:
            f.write(self.to_json())


class LaTeXResumeParser:
    """Parse LaTeX resume into structured data."""

    # Known technical skills for extraction
    KNOWN_SKILLS = [
        "Python",
        "Django",
        "Rust",
        "React",
        "Next.js",
        "Nest.js",
        "Unity",
        "C#",
        "C++",
        "C",
        "REST",
        "API",
        "DeepSeek",
        "BAML",
        "PyTorch",
        "MongoDB",
        "SQLite",
        "Supabase",
        "OCR",
        "AI",
        "ML",
        "Machine Learning",
        "Capacitor",
        "ShadCN",
        "PHP",
        "CSS",
        "LaTeX",
        "GLM",
        "Tokio",
        "Actix-web",
        "Ratatui",
        "Graphviz",
        "Docker",
        "Kubernetes",
        "Framer",
        "WordPress",
        "LSTM",
        "Streamlit",
    ]

    def __init__(self, latex_content: str):
        """Initialize with LaTeX content."""
        self.content = latex_content

    @classmethod
    def from_file(cls, file_path: str) -> "LaTeXResumeParser":
        """Create parser from file path."""
        with open(file_path, "r", encoding="utf-8") as f:
            return cls(f.read())

    def parse(self) -> ParsedResume:
        """Parse the complete resume."""
        return ParsedResume(
            name=self._extract_name(),
            email=self._extract_email(),
            phone=self._extract_phone(),
            address=self._extract_address(),
            linkedin=self._extract_linkedin(),
            education=self._extract_education(),
            experience=self._extract_experience(),
            projects=self._extract_projects(),
            skills=self._extract_skills(),
        )

    def _extract_name(self) -> str:
        """Extract name from \\name{} macro."""
        match = re.search(r"\\name\{([^}]+)\}", self.content)
        return match.group(1).strip() if match else ""

    def _extract_email(self) -> str:
        """Extract email from mailto link."""
        match = re.search(r"\\href\{mailto:([^}]+)\}", self.content)
        return match.group(1).strip() if match else ""

    def _extract_phone(self) -> str:
        """Extract phone number from address."""
        match = re.search(r"\\address\{([+\d]+)", self.content)
        return match.group(1).strip() if match else ""

    def _extract_address(self) -> str:
        """Extract address from first address macro."""
        match = re.search(r"\\address\{[+\d]+\s*\\\\\s*([^}]+)\}", self.content)
        return match.group(1).strip() if match else ""

    def _extract_linkedin(self) -> str:
        """Extract LinkedIn URL."""
        match = re.search(
            r"\\href\{(https://www\.linkedin\.com/[^}]+)\}", self.content
        )
        return match.group(1).strip() if match else ""

    def _extract_section(self, section_name: str) -> str:
        """Extract content of a specific rSection."""
        pattern = rf"\\begin\{{rSection\}}\{{{section_name}\}}(.*?)\\end\{{rSection\}}"
        match = re.search(pattern, self.content, re.DOTALL | re.IGNORECASE)
        return match.group(1).strip() if match else ""

    def _extract_education(self) -> List[Education]:
        """Parse Education section."""
        section = self._extract_section("Education")
        if not section:
            return []

        education_list = []

        # Parse main education entry
        degree_match = re.search(
            r"\{\\bf ([^}]+)\}:\s*([^\\]+)\\hfill\s*\{?([^}\n]+)\}?", section
        )
        if degree_match:
            edu = Education(
                degree=degree_match.group(1).strip(),
                institution=degree_match.group(2).strip(),
                date_range=degree_match.group(3).strip(),
            )

            # Extract GPA
            gpa_match = re.search(r"\{\\bf GPA\}:\s*([0-9.]+)", section)
            if gpa_match:
                edu.gpa = gpa_match.group(1).strip()

            # Extract other details
            details = []
            class_match = re.search(r"\{\\bf Class Standing\}:\s*([^\n\\]+)", section)
            if class_match:
                details.append(f"Class Standing: {class_match.group(1).strip()}")

            scholarship_match = re.search(
                r"\{\\bf ([^}]*Scholarship[^}]*)\}:\s*([^\n]+)", section
            )
            if scholarship_match:
                details.append(
                    f"{scholarship_match.group(1)}: {scholarship_match.group(2).strip()}"
                )

            edu.details = details
            education_list.append(edu)

        # Parse exchange program
        exchange_match = re.search(
            r"\{\\bf Exchange Program\}:\s*([^\\]+)\\hfill\s*\{?([^}\n]+)\}?", section
        )
        if exchange_match:
            exchange_edu = Education(
                degree="Exchange Program",
                institution=exchange_match.group(1).strip(),
                date_range=exchange_match.group(2).strip(),
            )
            # Look for exchange GPA
            exchange_gpa = re.search(
                r"Exchange Program\}.*?\\bf GPA\}:\s*([0-9.]+)", section, re.DOTALL
            )
            if exchange_gpa:
                exchange_edu.gpa = exchange_gpa.group(1).strip()
            education_list.append(exchange_edu)

        return education_list

    def _extract_experience(self) -> List[Experience]:
        """Parse EXPERIENCE section."""
        section = self._extract_section("EXPERIENCE")
        if not section:
            return []

        experiences = []

        # Split by \textbf entries
        entries = re.split(r"\\textbf\{", section)[1:]

        for entry in entries:
            # Extract title/org and date
            title_match = re.match(r"([^}]+)\}\s*\\hfill\s*([^\n]+)", entry)
            if title_match:
                title_org = title_match.group(1).strip()
                date_range = title_match.group(2).strip()

                # Split title and organization
                if "," in title_org:
                    parts = title_org.split(",", 1)
                    title = parts[0].strip()
                    organization = parts[1].strip()
                else:
                    title = title_org
                    organization = ""

                # Get description (rest of entry)
                desc_start = entry.find("\n")
                description = ""
                if desc_start > 0:
                    description = entry[desc_start:].strip()
                    # Clean LaTeX commands
                    description = self._clean_latex(description)

                # Extract skills mentioned
                skills = self._extract_skills_from_text(description)

                experiences.append(
                    Experience(
                        title=title,
                        organization=organization,
                        date_range=date_range,
                        description=description,
                        skills_mentioned=skills,
                    )
                )

        return experiences

    def _extract_projects(self) -> List[Project]:
        """Parse ACADEMIC PROJECTS section."""
        section = self._extract_section("ACADEMIC PROJECTS")
        if not section:
            return []

        projects = []

        # Split by \textbf entries (excluding commented lines)
        lines = [l for l in section.split("\n") if not l.strip().startswith("%")]
        section_clean = "\n".join(lines)
        entries = re.split(r"\\textbf\{", section_clean)[1:]

        for entry in entries:
            # Extract project name
            name_match = re.match(r"([^}]+)\}", entry)
            if name_match:
                name = name_match.group(1).strip()
                # Remove trailing period if present
                name = name.rstrip(".")

                # Get description
                desc_start = entry.find("}")
                description = ""
                if desc_start > 0:
                    description = entry[desc_start + 1 :].strip()
                    description = self._clean_latex(description)

                # Extract technologies
                technologies = self._extract_skills_from_text(description)

                projects.append(
                    Project(
                        name=name, description=description, technologies=technologies
                    )
                )

        return projects

    def _extract_skills(self) -> Dict[str, List[str]]:
        """Parse SKILLS section into categories."""
        section = self._extract_section("SKILLS")
        if not section:
            return {}

        skills = {}

        # Remove LaTeX comments and tabular setup lines
        section_lines = section.split("\n")
        section_lines = [l for l in section_lines
                        if not l.strip().startswith("%")
                        and not l.strip().startswith("\\begin{tabular")
                        and not l.strip().startswith("\\end{tabular")]
        section = "\n".join(section_lines)

        # Replace escaped ampersands with a placeholder
        section_clean = section.replace(r"\&", "AMPERSAND_PLACEHOLDER")

        # Parse each line in tabular format: Category & skill1, skill2, ... \\
        # Look for lines ending with \\
        lines = section_clean.split("\\\\")

        for line in lines:
            # Skip empty lines or lines without &
            if "&" not in line:
                continue

            # Split on first & only (column separator)
            parts = line.split("&", 1)
            if len(parts) != 2:
                continue

            category = parts[0].strip()
            skill_list = parts[1].strip()

            # Skip if category looks like LaTeX command/comment or is empty
            if not category or category.startswith("\\") or category.startswith("{") or category.startswith("%"):
                continue

            # Remove any LaTeX comments from category (lines starting with %)
            category_lines = [l for l in category.split("\n") if not l.strip().startswith("%")]
            category = " ".join(category_lines).strip()
            if not category:
                continue

            # Restore ampersands in category name
            category = category.replace("AMPERSAND_PLACEHOLDER", "&").strip()

            # Smart split on commas - don't split inside parentheses
            skill_items = self._smart_split_skills(skill_list)

            # Clean up skill items - remove empty and LaTeX artifacts
            skill_items = [s for s in skill_items if s and not s.startswith("\\")]
            if skill_items:
                skills[category] = skill_items

        return skills

    def _smart_split_skills(self, skill_list: str) -> List[str]:
        """Split skills by comma, but not inside parentheses."""
        result = []
        current = ""
        paren_depth = 0

        for char in skill_list:
            if char == "(":
                paren_depth += 1
                current += char
            elif char == ")":
                paren_depth -= 1
                current += char
            elif char == "," and paren_depth == 0:
                if current.strip():
                    result.append(current.strip())
                current = ""
            else:
                current += char

        if current.strip():
            result.append(current.strip())

        return result

    def _extract_skills_from_text(self, text: str) -> List[str]:
        """Extract skill keywords from text."""
        found = []
        text_lower = text.lower()
        for skill in self.KNOWN_SKILLS:
            if skill.lower() in text_lower:
                found.append(skill)
        return list(set(found))

    def _clean_latex(self, text: str) -> str:
        """Clean LaTeX commands from text."""
        # Remove common LaTeX commands
        text = re.sub(r"\\\\", " ", text)  # Line breaks
        text = re.sub(r"\\hfill", "", text)
        text = re.sub(r"\\textbf\{([^}]+)\}", r"\1", text)
        text = re.sub(r"\\textit\{([^}]+)\}", r"\1", text)
        text = re.sub(r"\\href\{[^}]+\}\{([^}]+)\}", r"\1", text)
        text = re.sub(r"\\[a-zA-Z]+\{([^}]+)\}", r"\1", text)
        text = re.sub(r"\\[a-zA-Z]+", "", text)
        text = re.sub(r"\{|\}", "", text)
        text = re.sub(r"\s+", " ", text)
        return text.strip()


def parse_resume(file_path: str) -> ParsedResume:
    """Convenience function to parse a resume file."""
    parser = LaTeXResumeParser.from_file(file_path)
    return parser.parse()


# Test the parser if run directly
if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1:
        file_path = sys.argv[1]
    else:
        file_path = "data/resume_faangpath.tex"

    try:
        resume = parse_resume(file_path)
        print(resume.to_json())
    except FileNotFoundError:
        print(f"File not found: {file_path}")
