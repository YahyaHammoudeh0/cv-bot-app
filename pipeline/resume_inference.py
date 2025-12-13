"""Resume inference engine for extracting structured data from resumes."""

import re
import json
from datetime import datetime
from typing import Dict, Any, List, Optional
from dataclasses import dataclass, field
import logging

logger = logging.getLogger(__name__)


@dataclass
class ResumeData:
    """Structured data extracted from a resume."""
    name: str = ""
    email: str = ""
    phone: str = ""
    linkedin_url: str = ""
    location: str = ""

    # Experience
    total_years_experience: int = 0
    current_title: str = ""
    current_company: str = ""

    # Education
    highest_education: str = ""  # "PhD", "Masters", "Bachelors", "Associate", "High School"
    education_field: str = ""

    # Skills
    skills: List[str] = field(default_factory=list)
    skill_years: Dict[str, int] = field(default_factory=dict)  # skill -> years

    # Languages
    languages: List[str] = field(default_factory=list)

    # Raw text for LLM context
    raw_text: str = ""


def parse_resume(resume_data: Dict[str, Any]) -> ResumeData:
    """
    Parse a resume dictionary and extract structured data.

    Args:
        resume_data: Parsed resume data (from LaTeX or JSON)

    Returns:
        ResumeData with extracted information
    """
    result = ResumeData()

    # Store raw text for LLM context
    result.raw_text = json.dumps(resume_data, indent=2)

    # Extract basic info
    result.name = resume_data.get('name', '')
    result.email = _extract_email(resume_data)
    result.phone = _extract_phone(resume_data)
    result.linkedin_url = _extract_linkedin(resume_data)
    result.location = resume_data.get('location', '') or resume_data.get('address', '')

    # Extract experience
    experience = resume_data.get('experience', [])
    if experience:
        result.total_years_experience = _calculate_total_years(experience)
        result.current_title = _get_current_title(experience)
        result.current_company = _get_current_company(experience)
        result.skill_years = _calculate_skill_years(experience, resume_data.get('skills', []))

    # Extract education
    education = resume_data.get('education', [])
    if education:
        result.highest_education = _get_highest_education(education)
        result.education_field = _get_education_field(education)

    # Extract skills
    skills = resume_data.get('skills', [])
    if isinstance(skills, list):
        result.skills = [s if isinstance(s, str) else str(s) for s in skills]
    elif isinstance(skills, dict):
        # Skills might be categorized
        all_skills = []
        for category, skill_list in skills.items():
            if isinstance(skill_list, list):
                all_skills.extend(skill_list)
        result.skills = all_skills

    # Extract languages
    result.languages = resume_data.get('languages', [])

    logger.info(f"[Resume Inference] Parsed: {result.name}, {result.total_years_experience} years experience")

    return result


def _extract_email(data: Dict) -> str:
    """Extract email from resume data."""
    # Direct field
    if data.get('email'):
        return data['email']

    # Search in contact info
    contact = data.get('contact', {})
    if isinstance(contact, dict):
        if contact.get('email'):
            return contact['email']

    # Search in raw text
    raw_text = json.dumps(data)
    email_match = re.search(r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}', raw_text)
    if email_match:
        return email_match.group()

    return ""


def _extract_phone(data: Dict) -> str:
    """Extract phone number from resume data."""
    # Direct field
    if data.get('phone'):
        return data['phone']

    # Search in contact info
    contact = data.get('contact', {})
    if isinstance(contact, dict):
        if contact.get('phone'):
            return contact['phone']

    # Search in raw text
    raw_text = json.dumps(data)
    # Match common phone formats
    phone_match = re.search(r'[\+]?[(]?[0-9]{1,3}[)]?[-\s\.]?[0-9]{3}[-\s\.]?[0-9]{4,6}', raw_text)
    if phone_match:
        return phone_match.group()

    return ""


def _extract_linkedin(data: Dict) -> str:
    """Extract LinkedIn URL from resume data."""
    if data.get('linkedin'):
        return data['linkedin']

    # Search in raw text
    raw_text = json.dumps(data)
    linkedin_match = re.search(r'linkedin\.com/in/[\w-]+', raw_text)
    if linkedin_match:
        return f"https://www.{linkedin_match.group()}"

    return ""


def _calculate_total_years(experience: List[Dict]) -> int:
    """Calculate total years of experience."""
    if not experience:
        return 0

    current_year = datetime.now().year
    earliest_year = current_year

    for job in experience:
        start = job.get('start_date', '') or job.get('start', '')

        # Extract year from start date
        year_match = re.search(r'(19|20)\d{2}', str(start))
        if year_match:
            year = int(year_match.group())
            earliest_year = min(earliest_year, year)

    return max(0, current_year - earliest_year)


def _get_current_title(experience: List[Dict]) -> str:
    """Get current/most recent job title."""
    if not experience:
        return ""

    # Assume first entry is most recent
    first_job = experience[0]
    return first_job.get('title', '') or first_job.get('position', '') or first_job.get('role', '')


def _get_current_company(experience: List[Dict]) -> str:
    """Get current/most recent company."""
    if not experience:
        return ""

    first_job = experience[0]
    return first_job.get('company', '') or first_job.get('organization', '') or first_job.get('employer', '')


def _calculate_skill_years(experience: List[Dict], skills: List[str]) -> Dict[str, int]:
    """Calculate approximate years of experience for each skill."""
    skill_years = {}
    current_year = datetime.now().year

    # Normalize skills for matching
    normalized_skills = {s.lower(): s for s in skills if isinstance(s, str)}

    for job in experience:
        # Get job duration
        start = job.get('start_date', '') or job.get('start', '')
        end = job.get('end_date', '') or job.get('end', '') or 'Present'

        start_year_match = re.search(r'(19|20)\d{2}', str(start))
        end_year_match = re.search(r'(19|20)\d{2}', str(end))

        start_year = int(start_year_match.group()) if start_year_match else current_year
        end_year = int(end_year_match.group()) if end_year_match else current_year

        duration = max(1, end_year - start_year)

        # Get job description
        description = str(job.get('description', '')) + ' ' + str(job.get('responsibilities', ''))
        description_lower = description.lower()

        # Check which skills are mentioned in this job
        for skill_lower, skill in normalized_skills.items():
            if skill_lower in description_lower:
                skill_years[skill] = skill_years.get(skill, 0) + duration

    return skill_years


def _get_highest_education(education: List[Dict]) -> str:
    """Get highest education level."""
    if not education:
        return ""

    levels = {
        'phd': 'PhD',
        'ph.d': 'PhD',
        'doctorate': 'PhD',
        'master': 'Masters',
        'msc': 'Masters',
        'mba': 'Masters',
        'ms ': 'Masters',
        'm.s.': 'Masters',
        'bachelor': 'Bachelors',
        'bsc': 'Bachelors',
        'b.s.': 'Bachelors',
        'ba ': 'Bachelors',
        'b.a.': 'Bachelors',
        'associate': 'Associate',
    }

    # Priority order
    priority = ['PhD', 'Masters', 'Bachelors', 'Associate', 'High School']

    found_levels = set()

    for edu in education:
        degree = str(edu.get('degree', '')).lower() + ' ' + str(edu.get('title', '')).lower()

        for key, level in levels.items():
            if key in degree:
                found_levels.add(level)

    # Return highest priority
    for level in priority:
        if level in found_levels:
            return level

    return ""


def _get_education_field(education: List[Dict]) -> str:
    """Get field of study from highest education."""
    if not education:
        return ""

    first_edu = education[0]
    return first_edu.get('field', '') or first_edu.get('major', '') or first_edu.get('subject', '')


def detect_country_from_location(location: str) -> str:
    """
    Detect country from a job location string.

    Args:
        location: Location string like "Remote, USA" or "Berlin, Germany"

    Returns:
        Country name or "Unknown"
    """
    location_lower = location.lower()

    # Country mappings
    countries = {
        'usa': 'USA',
        'united states': 'USA',
        'us': 'USA',
        'america': 'USA',
        'uk': 'UK',
        'united kingdom': 'UK',
        'england': 'UK',
        'britain': 'UK',
        'germany': 'Germany',
        'deutschland': 'Germany',
        'canada': 'Canada',
        'australia': 'Australia',
        'france': 'France',
        'netherlands': 'Netherlands',
        'holland': 'Netherlands',
        'spain': 'Spain',
        'italy': 'Italy',
        'india': 'India',
        'singapore': 'Singapore',
        'japan': 'Japan',
        'china': 'China',
        'brazil': 'Brazil',
        'mexico': 'Mexico',
        'ireland': 'Ireland',
        'switzerland': 'Switzerland',
        'sweden': 'Sweden',
        'norway': 'Norway',
        'denmark': 'Denmark',
        'finland': 'Finland',
        'poland': 'Poland',
        'portugal': 'Portugal',
        'israel': 'Israel',
        'uae': 'UAE',
        'dubai': 'UAE',
    }

    # US state abbreviations (indicates USA)
    us_states = [
        'al', 'ak', 'az', 'ar', 'ca', 'co', 'ct', 'de', 'fl', 'ga',
        'hi', 'id', 'il', 'in', 'ia', 'ks', 'ky', 'la', 'me', 'md',
        'ma', 'mi', 'mn', 'ms', 'mo', 'mt', 'ne', 'nv', 'nh', 'nj',
        'nm', 'ny', 'nc', 'nd', 'oh', 'ok', 'or', 'pa', 'ri', 'sc',
        'sd', 'tn', 'tx', 'ut', 'vt', 'va', 'wa', 'wv', 'wi', 'wy',
    ]

    # US cities (common tech hubs)
    us_cities = [
        'san francisco', 'new york', 'los angeles', 'seattle', 'austin',
        'boston', 'chicago', 'denver', 'atlanta', 'miami', 'dallas',
        'houston', 'phoenix', 'san diego', 'portland', 'silicon valley',
        'palo alto', 'mountain view', 'sunnyvale', 'cupertino',
    ]

    # Check explicit country names
    for key, country in countries.items():
        if key in location_lower:
            return country

    # Check for US states
    words = re.findall(r'\b([a-z]{2})\b', location_lower)
    for word in words:
        if word in us_states:
            return 'USA'

    # Check for US cities
    for city in us_cities:
        if city in location_lower:
            return 'USA'

    # Remote jobs - default to user's preference
    if 'remote' in location_lower and ',' not in location:
        return 'Remote'

    return 'Unknown'


def infer_answer(
    question: str,
    resume_data: ResumeData,
    profile_data: Optional[Dict] = None,
    job_country: str = 'Unknown'
) -> tuple[str, str, float]:
    """
    Infer an answer to a question based on resume data.

    Args:
        question: The question text
        resume_data: Parsed resume data
        profile_data: Optional user profile data
        job_country: Country of the job

    Returns:
        Tuple of (answer, source, confidence)
        source is one of: "resume", "profile", "inferred", "unknown"
    """
    question_lower = question.lower()
    profile_data = profile_data or {}

    # Phone number
    if any(x in question_lower for x in ['phone', 'mobile', 'telephone', 'contact number']):
        if profile_data.get('phone'):
            return profile_data['phone'], 'profile', 1.0
        if resume_data.phone:
            return resume_data.phone, 'resume', 1.0
        return '', 'unknown', 0.0

    # Email
    if 'email' in question_lower:
        if profile_data.get('email'):
            return profile_data['email'], 'profile', 1.0
        if resume_data.email:
            return resume_data.email, 'resume', 1.0
        return '', 'unknown', 0.0

    # Name
    if any(x in question_lower for x in ['first name', 'full name', 'your name']):
        if resume_data.name:
            return resume_data.name, 'resume', 1.0
        if profile_data.get('name'):
            return profile_data['name'], 'profile', 1.0
        return '', 'unknown', 0.0

    # LinkedIn
    if 'linkedin' in question_lower:
        if profile_data.get('linkedin_url'):
            return profile_data['linkedin_url'], 'profile', 1.0
        if resume_data.linkedin_url:
            return resume_data.linkedin_url, 'resume', 1.0
        return '', 'unknown', 0.0

    # Years of experience (total)
    if 'year' in question_lower and 'experience' in question_lower:
        # Check for specific skill
        for skill in resume_data.skills:
            if skill.lower() in question_lower:
                years = resume_data.skill_years.get(skill, 0)
                if years > 0:
                    return str(years), 'resume', 0.8

        # Total experience
        if resume_data.total_years_experience > 0:
            return str(resume_data.total_years_experience), 'resume', 0.9
        return '3', 'inferred', 0.5

    # Current title
    if any(x in question_lower for x in ['current title', 'job title', 'current position']):
        if resume_data.current_title:
            return resume_data.current_title, 'resume', 1.0
        return '', 'unknown', 0.0

    # Current company
    if any(x in question_lower for x in ['current company', 'current employer', 'where do you work']):
        if resume_data.current_company:
            return resume_data.current_company, 'resume', 1.0
        return '', 'unknown', 0.0

    # Education level
    if any(x in question_lower for x in ['education', 'degree', 'highest level']):
        if resume_data.highest_education:
            return resume_data.highest_education, 'resume', 0.9
        return '', 'unknown', 0.0

    # Work authorization
    if any(x in question_lower for x in ['authorized', 'authorization', 'legally work', 'work permit']):
        # Check profile for country-specific auth
        auth_status = profile_data.get('work_authorizations', {}).get(job_country)
        if auth_status:
            if auth_status in ['Citizen', 'Permanent Resident', 'Work Visa', 'Authorized']:
                return 'Yes', 'profile', 1.0
            elif auth_status == 'Not Authorized':
                return 'No', 'profile', 1.0
            elif auth_status == 'Need Sponsorship':
                return 'Yes', 'profile', 0.8  # Authorized but needs sponsorship
        return '', 'unknown', 0.0

    # Sponsorship required
    if 'sponsor' in question_lower:
        auth_status = profile_data.get('work_authorizations', {}).get(job_country)
        if auth_status:
            if auth_status == 'Need Sponsorship':
                return 'Yes', 'profile', 1.0
            elif auth_status in ['Citizen', 'Permanent Resident']:
                return 'No', 'profile', 1.0
        return '', 'unknown', 0.0

    # Location/City
    if any(x in question_lower for x in ['city', 'location', 'where are you']):
        if resume_data.location:
            return resume_data.location, 'resume', 0.8
        return '', 'unknown', 0.0

    # Salary expectations
    if any(x in question_lower for x in ['salary', 'compensation', 'pay expectation']):
        # This should come from profile or user input
        if profile_data.get('salary_expectation'):
            return profile_data['salary_expectation'], 'profile', 1.0
        return '', 'unknown', 0.0

    # Start date / availability
    if any(x in question_lower for x in ['start date', 'available to start', 'when can you start']):
        return 'Immediately', 'inferred', 0.7

    # Default: unknown
    return '', 'unknown', 0.0
