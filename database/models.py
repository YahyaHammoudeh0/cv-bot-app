"""SQLAlchemy database models for job tracking."""

from datetime import datetime
from enum import Enum as PyEnum
from typing import Optional

from sqlalchemy import (
    create_engine,
    Column,
    Integer,
    String,
    DateTime,
    Boolean,
    Text,
    Float,
    Enum,
    ForeignKey,
    UniqueConstraint,
)
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, relationship

Base = declarative_base()


class ApplicationStatus(PyEnum):
    """Status of a job application."""

    PENDING = "pending"
    SUBMITTED = "submitted"
    REJECTED = "rejected"
    INTERVIEW = "interview"
    OFFER = "offer"
    WITHDRAWN = "withdrawn"
    BOUNCER_REJECTED = "bouncer_rejected"
    FAILED = "failed"


class BouncerResult(PyEnum):
    """Result of bouncer eligibility check."""

    ELIGIBLE = "eligible"
    INELIGIBLE = "ineligible"
    AMBIGUOUS = "ambiguous"


class Job(Base):
    """Job listing record."""

    __tablename__ = "jobs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    platform = Column(String(50), nullable=False, index=True)
    platform_job_id = Column(String(255))
    url = Column(String(1024), nullable=False, unique=True, index=True)
    title = Column(String(255), nullable=False)
    company = Column(String(255), nullable=False)
    location = Column(String(255))
    description = Column(Text)
    requirements = Column(Text)
    salary = Column(String(100))
    posted_date = Column(DateTime)
    discovered_date = Column(DateTime, default=datetime.utcnow)
    is_easy_apply = Column(Boolean, default=False)
    is_remote = Column(Boolean, default=False)

    # Bouncer analysis
    bouncer_eligible = Column(Boolean)
    bouncer_confidence = Column(Float)
    bouncer_reason = Column(Text)
    bouncer_method = Column(String(50))  # "keyword" or "llm"
    bouncer_analyzed_at = Column(DateTime)
    bouncer_red_flags = Column(Text)  # JSON list of red flags

    # Relationships
    applications = relationship("Application", back_populates="job")
    runs = relationship("Run", secondary="run_jobs", back_populates="jobs")
    tailored_cvs = relationship("TailoredCV", back_populates="job")

    def __repr__(self):
        return f"<Job(id={self.id}, title='{self.title}', company='{self.company}')>"


class Application(Base):
    """Job application record."""

    __tablename__ = "applications"

    id = Column(Integer, primary_key=True, autoincrement=True)
    job_id = Column(Integer, ForeignKey("jobs.id"), nullable=False, index=True)
    status = Column(
        Enum(ApplicationStatus), default=ApplicationStatus.PENDING, index=True
    )

    # Application details
    applied_at = Column(DateTime)
    resume_version = Column(String(255))  # Path to tailored resume
    cover_letter = Column(Text)
    cover_letter_variant = Column(String(50))  # standard/short_pitch/email

    # Tracking
    response_date = Column(DateTime)
    interview_date = Column(DateTime)
    notes = Column(Text)

    # Error handling
    last_error = Column(Text)
    retry_count = Column(Integer, default=0)

    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    job = relationship("Job", back_populates="applications")

    def __repr__(self):
        return f"<Application(id={self.id}, job_id={self.job_id}, status={self.status})>"


class DailyStats(Base):
    """Daily application statistics."""

    __tablename__ = "daily_stats"

    id = Column(Integer, primary_key=True, autoincrement=True)
    date = Column(DateTime, nullable=False, unique=True, index=True)
    jobs_discovered = Column(Integer, default=0)
    jobs_analyzed = Column(Integer, default=0)
    bouncer_passed = Column(Integer, default=0)
    bouncer_rejected = Column(Integer, default=0)
    applications_submitted = Column(Integer, default=0)
    applications_failed = Column(Integer, default=0)
    llm_api_calls = Column(Integer, default=0)
    llm_tokens_used = Column(Integer, default=0)

    def __repr__(self):
        return f"<DailyStats(date={self.date}, submitted={self.applications_submitted})>"


class SearchHistory(Base):
    """Track job search queries."""

    __tablename__ = "search_history"

    id = Column(Integer, primary_key=True, autoincrement=True)
    platform = Column(String(50), nullable=False)
    query = Column(String(255), nullable=False)
    location = Column(String(255))
    filters = Column(Text)  # JSON filters
    results_count = Column(Integer, default=0)
    searched_at = Column(DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f"<SearchHistory(platform='{self.platform}', query='{self.query}')>"


class Run(Base):
    """Track full pipeline runs."""

    __tablename__ = "runs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    resume_name = Column(String(255), nullable=False)
    location = Column(String(255))
    search_queries = Column(Text)  # JSON list of queries/titles used
    total_jobs_found = Column(Integer, default=0)
    eligible_jobs_count = Column(Integer, default=0)
    rejected_count = Column(Integer, default=0)
    search_duration_seconds = Column(Float, default=0.0)
    status = Column(String(50), default="completed")  # completed, failed
    created_at = Column(DateTime, default=datetime.utcnow)
    completed_at = Column(DateTime)

    # Relationships
    jobs = relationship("Job", secondary="run_jobs", back_populates="runs")
    tailored_cvs = relationship("TailoredCV", back_populates="run")

    def __repr__(self):
        return f"<Run(id={self.id}, resume='{self.resume_name}', created_at={self.created_at})>"


class RunJob(Base):
    """Association table between runs and jobs."""

    __tablename__ = "run_jobs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    run_id = Column(Integer, ForeignKey("runs.id"), nullable=False, index=True)
    job_id = Column(Integer, ForeignKey("jobs.id"), nullable=False, index=True)
    added_at = Column(DateTime, default=datetime.utcnow)

    # Ensure unique combination
    __table_args__ = (UniqueConstraint('run_id', 'job_id', name='uq_run_job'),)


class TailoredCV(Base):
    """Track tailored CVs generated during runs."""

    __tablename__ = "tailored_cvs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    run_id = Column(Integer, ForeignKey("runs.id"), nullable=False, index=True)
    job_id = Column(Integer, ForeignKey("jobs.id"), nullable=True, index=True)  # May not always have job association
    file_path = Column(String(1024), nullable=False, unique=True)
    latex_content = Column(Text)  # Store LaTeX content for easy retrieval
    pdf_path = Column(String(1024))
    created_at = Column(DateTime, default=datetime.utcnow)

    # Relationships
    run = relationship("Run", back_populates="tailored_cvs")
    job = relationship("Job", back_populates="tailored_cvs")

    def __repr__(self):
        return f"<TailoredCV(id={self.id}, path='{self.file_path}')>"


class RunSnapshot(Base):
    """Persist a full UI/pipeline snapshot for a run (chat-like history)."""

    __tablename__ = "run_snapshots"

    id = Column(Integer, primary_key=True, autoincrement=True)
    run_id = Column(Integer, ForeignKey("runs.id"), nullable=False, unique=True, index=True)
    snapshot_json = Column(Text, nullable=False)  # JSON blob of state + results
    created_at = Column(DateTime, default=datetime.utcnow)

    run = relationship("Run")

    def __repr__(self):
        return f"<RunSnapshot(run_id={self.run_id})>"


class UserProfile(Base):
    """User profile for application automation."""

    __tablename__ = "user_profiles"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(255))
    email = Column(String(255))
    phone = Column(String(50))
    linkedin_url = Column(String(1024))
    address = Column(Text)

    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    work_authorizations = relationship("WorkAuthorization", back_populates="user", cascade="all, delete-orphan")
    learned_answers = relationship("LearnedAnswer", back_populates="user", cascade="all, delete-orphan")

    def __repr__(self):
        return f"<UserProfile(id={self.id}, name='{self.name}')>"


class WorkAuthorization(Base):
    """Per-country work authorization status."""

    __tablename__ = "work_authorizations"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("user_profiles.id"), nullable=False, index=True)
    country = Column(String(100), nullable=False)  # "USA", "UK", "Germany", etc.
    status = Column(String(50), nullable=False)  # "citizen", "authorized", "need_sponsorship", "not_authorized"
    visa_type = Column(String(100))  # Optional: "H1B", "Green Card", etc.

    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    user = relationship("UserProfile", back_populates="work_authorizations")

    # Unique constraint: one status per country per user
    __table_args__ = (UniqueConstraint('user_id', 'country', name='uq_user_country'),)

    def __repr__(self):
        return f"<WorkAuthorization(user_id={self.user_id}, country='{self.country}', status='{self.status}')>"


class LearnedAnswer(Base):
    """Stored question-answer pairs learned from user corrections."""

    __tablename__ = "learned_answers"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("user_profiles.id"), nullable=False, index=True)

    # Question identification
    question_text = Column(Text, nullable=False)  # Original question
    question_hash = Column(String(64), nullable=False, index=True)  # SHA256 for fast lookup
    question_keywords = Column(Text)  # Extracted keywords for fuzzy matching

    # Answer
    answer_text = Column(Text, nullable=False)
    answer_type = Column(String(50))  # "text", "select", "radio", "checkbox"

    # Metadata
    source = Column(String(50), default="user_input")  # "resume", "profile", "user_input", "ai_generated"
    confidence = Column(Float, default=1.0)  # 0.0-1.0
    usage_count = Column(Integer, default=0)
    last_used_at = Column(DateTime)

    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    user = relationship("UserProfile", back_populates="learned_answers")

    # Unique constraint: one answer per question per user
    __table_args__ = (UniqueConstraint('user_id', 'question_hash', name='uq_user_question'),)

    def __repr__(self):
        return f"<LearnedAnswer(question='{self.question_text[:30]}...', source='{self.source}')>"


# Database initialization
_engine = None
_Session = None


def init_db(database_url: str = "sqlite:///database/cv_bot.db"):
    """Initialize the database and create tables."""
    global _engine, _Session

    _engine = create_engine(database_url, echo=False)
    Base.metadata.create_all(_engine)
    _Session = sessionmaker(bind=_engine)
    return get_session()


def get_session():
    """Get a new database session."""
    global _Session
    if _Session is None:
        raise RuntimeError("Database not initialized. Call init_db() first.")
    return _Session()


def get_engine():
    """Get the database engine."""
    global _engine
    if _engine is None:
        raise RuntimeError("Database not initialized. Call init_db() first.")
    return _engine
