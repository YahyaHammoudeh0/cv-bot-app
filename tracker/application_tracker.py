"""Track and manage job applications."""

from datetime import datetime, date
from typing import List, Optional, Dict, Any
from sqlalchemy.orm import Session

from database.models import (
    Job,
    Application,
    ApplicationStatus,
    DailyStats,
    init_db,
    get_session,
)
from platforms.base_platform import JobListing, ApplicationResult


class ApplicationTracker:
    """Track job applications and statistics."""

    def __init__(self, session: Optional[Session] = None):
        """
        Initialize the tracker.

        Args:
            session: SQLAlchemy session (creates one if not provided)
        """
        self.session = session or get_session()

    def add_job(self, job_listing: JobListing, bouncer_result: Optional[Dict] = None) -> Job:
        """
        Add a discovered job to the database.

        Args:
            job_listing: JobListing from platform
            bouncer_result: Optional bouncer analysis result

        Returns:
            Job database object
        """
        # Check if job already exists
        existing = self.session.query(Job).filter(Job.url == job_listing.url).first()
        if existing:
            return existing

        job = Job(
            platform=job_listing.platform,
            platform_job_id=job_listing.id,
            url=job_listing.url,
            title=job_listing.title,
            company=job_listing.company,
            location=job_listing.location,
            description=job_listing.description,
            requirements=job_listing.requirements,
            salary=job_listing.salary,
            posted_date=job_listing.posted_date,
            discovered_date=job_listing.discovered_date,
            is_easy_apply=job_listing.easy_apply,
            is_remote=job_listing.is_remote,
        )

        if bouncer_result:
            job.bouncer_eligible = bouncer_result.get("eligible")
            job.bouncer_confidence = bouncer_result.get("confidence")
            job.bouncer_reason = bouncer_result.get("reason")
            job.bouncer_method = bouncer_result.get("method")
            job.bouncer_analyzed_at = datetime.utcnow()

        self.session.add(job)
        self.session.commit()

        # Update daily stats
        self._increment_daily_stat("jobs_discovered")

        return job

    def record_application(
        self,
        job: Job,
        result: ApplicationResult,
        resume_version: str,
        cover_letter: Optional[str] = None,
        cover_letter_variant: Optional[str] = None,
    ) -> Optional[Application]:
        """
        Record a job application.

        Args:
            job: Job being applied to
            result: Application result from platform
            resume_version: Path to resume used
            cover_letter: Cover letter text
            cover_letter_variant: Type of cover letter

        Returns:
            Application database object, or existing Application if already applied
        """
        # Check for existing successful application to prevent duplicates
        existing = self.session.query(Application).filter(
            Application.job_id == job.id,
            Application.status.in_([
                ApplicationStatus.SUBMITTED,
                ApplicationStatus.INTERVIEW,
                ApplicationStatus.OFFER
            ])
        ).first()
        if existing:
            # Already applied to this job successfully
            return existing

        application = Application(
            job_id=job.id,
            status=ApplicationStatus.SUBMITTED if result.success else ApplicationStatus.FAILED,
            applied_at=result.applied_at,
            resume_version=resume_version,
            cover_letter=cover_letter,
            cover_letter_variant=cover_letter_variant,
            notes=result.message,
            last_error="; ".join(result.errors) if result.errors else None,
        )

        self.session.add(application)
        self.session.commit()

        # Update daily stats
        if result.success:
            self._increment_daily_stat("applications_submitted")
        else:
            self._increment_daily_stat("applications_failed")

        return application

    def record_bouncer_result(self, job: Job, bouncer_result: Dict) -> None:
        """
        Update job with bouncer analysis result.

        Args:
            job: Job to update
            bouncer_result: Bouncer decision dict
        """
        job.bouncer_eligible = bouncer_result.get("eligible")
        job.bouncer_confidence = bouncer_result.get("confidence")
        job.bouncer_reason = bouncer_result.get("reason")
        job.bouncer_method = bouncer_result.get("method")
        job.bouncer_analyzed_at = datetime.utcnow()

        self.session.commit()

        # Update stats
        self._increment_daily_stat("jobs_analyzed")
        if bouncer_result.get("eligible"):
            self._increment_daily_stat("bouncer_passed")
        else:
            self._increment_daily_stat("bouncer_rejected")

    def get_unapplied_jobs(
        self, platform: Optional[str] = None, eligible_only: bool = True
    ) -> List[Job]:
        """
        Get jobs that haven't been applied to yet.

        Args:
            platform: Filter by platform
            eligible_only: Only return bouncer-approved jobs

        Returns:
            List of Job objects
        """
        query = self.session.query(Job).filter(
            ~Job.applications.any()  # No applications
        )

        if platform:
            query = query.filter(Job.platform == platform)

        if eligible_only:
            query = query.filter(Job.bouncer_eligible == True)

        return query.all()

    def get_applications_today(self) -> int:
        """Get count of applications submitted today."""
        today = date.today()
        return (
            self.session.query(Application)
            .filter(Application.applied_at >= datetime(today.year, today.month, today.day))
            .filter(Application.status == ApplicationStatus.SUBMITTED)
            .count()
        )

    def get_stats(self) -> Dict[str, Any]:
        """Get overall statistics."""
        total_jobs = self.session.query(Job).count()
        total_applications = self.session.query(Application).count()
        submitted = (
            self.session.query(Application)
            .filter(Application.status == ApplicationStatus.SUBMITTED)
            .count()
        )
        interviews = (
            self.session.query(Application)
            .filter(Application.status == ApplicationStatus.INTERVIEW)
            .count()
        )
        offers = (
            self.session.query(Application)
            .filter(Application.status == ApplicationStatus.OFFER)
            .count()
        )

        return {
            "total_jobs_discovered": total_jobs,
            "total_applications": total_applications,
            "applications_submitted": submitted,
            "interviews": interviews,
            "offers": offers,
            "success_rate": interviews / submitted if submitted > 0 else 0,
        }

    def _increment_daily_stat(self, field: str) -> None:
        """Increment a daily statistic."""
        today = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)

        stats = self.session.query(DailyStats).filter(DailyStats.date == today).first()

        if not stats:
            stats = DailyStats(date=today)
            self.session.add(stats)

        current = getattr(stats, field, 0) or 0
        setattr(stats, field, current + 1)
        self.session.commit()

    def _get_or_create_daily_stats(self) -> DailyStats:
        """Get or create today's stats record."""
        today = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)

        stats = self.session.query(DailyStats).filter(DailyStats.date == today).first()

        if not stats:
            stats = DailyStats(date=today)
            self.session.add(stats)
            self.session.commit()

        return stats


def create_tracker() -> ApplicationTracker:
    """Create application tracker with database."""
    from config.settings import settings

    init_db(settings.database_url)
    return ApplicationTracker()
