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
