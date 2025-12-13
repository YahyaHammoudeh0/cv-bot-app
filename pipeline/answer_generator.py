"""Answer generator pipeline for Easy Apply questions."""

import hashlib
import logging
import os
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from datetime import datetime

from database.models import (
    init_db, get_session, UserProfile, WorkAuthorization, LearnedAnswer
)
from pipeline.resume_inference import (
    ResumeData, parse_resume, detect_country_from_location, infer_answer
)
from config.settings import settings

logger = logging.getLogger(__name__)


@dataclass
class AnsweredQuestion:
    """A question with its generated answer."""
    label: str
    field_type: str
    answer: str
    source: str  # "resume", "profile", "learned", "ai_generated", "unknown"
    confidence: float  # 0.0 to 1.0
    options: List[str] = field(default_factory=list)
    required: bool = False
    needs_review: bool = False  # Flag for user to check
    page_number: int = 1  # Which page of the form this question is on


class AnswerGenerator:
    """
    Generate answers for Easy Apply questions using a priority chain:
    1. Resume data (inferred)
    2. User profile (phone, email, etc.)
    3. Work authorization (per country)
    4. Learned answers (from previous applications)
    5. LLM generation (if above fail)
    6. Flag as unknown (if LLM can't answer)
    """

    def __init__(self, resume_data: Dict[str, Any], user_profile_id: Optional[int] = None):
        """
        Initialize the answer generator.

        Args:
            resume_data: Parsed resume dictionary
            user_profile_id: ID of user profile in database
        """
        self.resume_data = resume_data
        self.parsed_resume = parse_resume(resume_data)
        self.user_profile_id = user_profile_id
        self.profile = None
        self.work_auths = {}
        self.learned_answers = {}

        # Load profile data from database
        self._load_profile_data()

    def _load_profile_data(self):
        """Load user profile and learned answers from database."""
        if not self.user_profile_id:
            return

        try:
            init_db(settings.database_url)
            session = get_session()

            # Get profile
            self.profile = session.query(UserProfile).get(self.user_profile_id)
            if self.profile:
                # Load work authorizations as dict
                for auth in self.profile.work_authorizations:
                    self.work_auths[auth.country] = auth.status

                # Load learned answers as dict (question_hash -> answer_text)
                for answer in self.profile.learned_answers:
                    self.learned_answers[answer.question_hash] = {
                        'answer': answer.answer_text,
                        'source': answer.source,
                        'confidence': answer.confidence,
                    }

            session.close()
            logger.info(f"[Answer Gen] Loaded profile with {len(self.work_auths)} authorizations, {len(self.learned_answers)} learned answers")

        except Exception as e:
            logger.warning(f"[Answer Gen] Could not load profile data: {e}")

    def generate_answers(
        self,
        questions: List[Dict],
        job_location: str = "",
        job_title: str = "",
        company: str = ""
    ) -> List[AnsweredQuestion]:
        """
        Generate answers for a list of questions.

        Args:
            questions: List of question dicts with 'label', 'field_type', 'options', 'required'
            job_location: Job location for country detection
            job_title: Job title for context
            company: Company name for context

        Returns:
            List of AnsweredQuestion objects
        """
        # Detect country from job location
        job_country = detect_country_from_location(job_location)
        logger.info(f"[Answer Gen] Detected job country: {job_country}")

        # Build profile data dict for inference
        profile_data = {}
        if self.profile:
            profile_data = {
                'name': self.profile.name,
                'email': self.profile.email,
                'phone': self.profile.phone,
                'linkedin_url': self.profile.linkedin_url,
                'work_authorizations': self.work_auths,
            }

        results = []
        for q in questions:
            answered = self._answer_single_question(
                q,
                profile_data,
                job_country,
                job_title,
                company
            )
            results.append(answered)

        return results

    def _answer_single_question(
        self,
        question: Dict,
        profile_data: Dict,
        job_country: str,
        job_title: str,
        company: str
    ) -> AnsweredQuestion:
        """Generate answer for a single question."""
        label = question.get('label', '')
        field_type = question.get('field_type', 'text')
        options = question.get('options', [])
        required = question.get('required', False)
        page_number = question.get('page', 1)

        # Step 1: Check learned answers
        question_hash = self._hash_question(label)
        if question_hash in self.learned_answers:
            learned = self.learned_answers[question_hash]
            return AnsweredQuestion(
                label=label,
                field_type=field_type,
                answer=learned['answer'],
                source='learned',
                confidence=learned.get('confidence', 0.9),
                options=options,
                required=required,
                needs_review=False,
                page_number=page_number,
            )

        # Step 2: Try resume/profile inference
        answer, source, confidence = infer_answer(
            label,
            self.parsed_resume,
            profile_data,
            job_country
        )

        if answer and source != 'unknown':
            return AnsweredQuestion(
                label=label,
                field_type=field_type,
                answer=answer,
                source=source,
                confidence=confidence,
                options=options,
                required=required,
                needs_review=confidence < 0.8,
                page_number=page_number,
            )

        # Step 3: For select/radio, pick first option as default
        if field_type in ['select', 'radio'] and options:
            return AnsweredQuestion(
                label=label,
                field_type=field_type,
                answer=options[0],
                source='inferred',
                confidence=0.5,
                options=options,
                required=required,
                needs_review=True,
                page_number=page_number,
            )

        # Step 4: Try LLM generation for text questions
        if field_type in ['text', 'textarea']:
            llm_answer = self._generate_llm_answer(
                label, job_title, company, job_country
            )
            if llm_answer:
                return AnsweredQuestion(
                    label=label,
                    field_type=field_type,
                    answer=llm_answer,
                    source='ai_generated',
                    confidence=0.7,
                    options=options,
                    required=required,
                    needs_review=True,
                    page_number=page_number,
                )

        # Step 5: Flag as unknown
        return AnsweredQuestion(
            label=label,
            field_type=field_type,
            answer='',
            source='unknown',
            confidence=0.0,
            options=options,
            required=required,
            needs_review=True,
            page_number=page_number,
        )

    def _hash_question(self, question: str) -> str:
        """Create a hash for a question for lookup."""
        # Normalize question
        normalized = question.lower().strip()
        # Remove common prefixes/suffixes
        normalized = normalized.replace('*', '').replace('(required)', '').strip()
        return hashlib.sha256(normalized.encode()).hexdigest()[:16]

    def _generate_llm_answer(
        self,
        question: str,
        job_title: str,
        company: str,
        job_country: str
    ) -> str:
        """Generate an answer using LLM."""
        try:
            # Check for API key
            api_key = os.environ.get("OPENROUTER_API_KEY")
            if not api_key:
                return ""

            from openai import OpenAI

            client = OpenAI(
                base_url="https://openrouter.ai/api/v1",
                api_key=api_key,
            )

            # Build prompt
            prompt = f"""You are helping fill out a job application form.

Job: {job_title} at {company}
Location: {job_country}

Question: {question}

Resume Summary:
- Name: {self.parsed_resume.name}
- Current Role: {self.parsed_resume.current_title} at {self.parsed_resume.current_company}
- Years of Experience: {self.parsed_resume.total_years_experience}
- Education: {self.parsed_resume.highest_education} in {self.parsed_resume.education_field}
- Skills: {', '.join(self.parsed_resume.skills[:15])}

Generate a professional, concise answer for this application question.
If the question cannot be answered from the resume (e.g., government ID, specific personal info), respond with exactly: CANNOT_ANSWER

Keep the answer brief (1-3 sentences max for text questions, single word/number for simple questions)."""

            response = client.chat.completions.create(
                model="openai/gpt-4o-mini",
                messages=[{"role": "user", "content": prompt}],
                max_tokens=150,
                temperature=0.3,
            )

            answer = response.choices[0].message.content.strip()

            if "CANNOT_ANSWER" in answer:
                return ""

            return answer

        except Exception as e:
            logger.warning(f"[Answer Gen] LLM generation failed: {e}")
            return ""

    def save_learned_answer(self, question: str, answer: str, source: str = "user_input"):
        """
        Save an answer to the learned answers database.

        Args:
            question: The question text
            answer: The answer text
            source: Source of the answer
        """
        if not self.user_profile_id:
            return

        try:
            init_db(settings.database_url)
            session = get_session()

            question_hash = self._hash_question(question)

            # Check if exists
            existing = session.query(LearnedAnswer).filter(
                LearnedAnswer.user_id == self.user_profile_id,
                LearnedAnswer.question_hash == question_hash
            ).first()

            if existing:
                # Update existing
                existing.answer_text = answer
                existing.source = source
                existing.usage_count += 1
                existing.last_used_at = datetime.utcnow()
            else:
                # Create new
                new_answer = LearnedAnswer(
                    user_id=self.user_profile_id,
                    question_text=question,
                    question_hash=question_hash,
                    answer_text=answer,
                    source=source,
                    confidence=1.0,
                    usage_count=1,
                    last_used_at=datetime.utcnow(),
                )
                session.add(new_answer)

            session.commit()
            session.close()

            # Update local cache
            self.learned_answers[question_hash] = {
                'answer': answer,
                'source': source,
                'confidence': 1.0,
            }

            logger.info(f"[Answer Gen] Saved learned answer for: {question[:50]}...")

        except Exception as e:
            logger.error(f"[Answer Gen] Failed to save learned answer: {e}")


def generate_all_answers(
    questions: List[Dict],
    resume_data: Dict[str, Any],
    user_profile_id: Optional[int] = None,
    job_location: str = "",
    job_title: str = "",
    company: str = ""
) -> List[AnsweredQuestion]:
    """
    Convenience function to generate answers for all questions.

    Args:
        questions: List of question dicts
        resume_data: Parsed resume dictionary
        user_profile_id: Optional user profile ID
        job_location: Job location
        job_title: Job title
        company: Company name

    Returns:
        List of AnsweredQuestion objects
    """
    generator = AnswerGenerator(resume_data, user_profile_id)
    return generator.generate_answers(
        questions,
        job_location=job_location,
        job_title=job_title,
        company=company
    )
