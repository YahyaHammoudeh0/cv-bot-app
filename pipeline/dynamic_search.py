"""Dynamic search pipeline - CV to applications."""

import asyncio
import json
import logging
from typing import List, Dict, Any, Optional, Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from .job_suggester import JobSuggester, JobTitleSuggestion
from resume.latex_generator import compile_latex_to_pdf
from database.models import init_db, get_session, Run, Job, RunJob, TailoredCV, RunSnapshot

logger = logging.getLogger(__name__)


@dataclass
class JobMatch:
    """A job that matches the CV."""

    job_id: str
    title: str
    company: str
    location: str
    url: str
    description: str
    easy_apply: bool
    match_score: float  # From bouncer analysis
    match_reason: str
    search_query: str  # Which query found this job
    cover_letter: Optional[str] = None
    tailored_cv_path: Optional[str] = None


@dataclass
class PipelineResult:
    """Result of the full pipeline run."""

    resume_name: str
    suggested_titles: List[JobTitleSuggestion]
    total_jobs_found: int
    eligible_jobs: List[JobMatch]
    rejected_count: int
    search_duration_seconds: float
    timestamp: datetime = field(default_factory=datetime.utcnow)


class DynamicSearchPipeline:
    """
    Full pipeline: CV -> Job Titles -> Search -> Filter -> Cover Letters

    Usage:
        pipeline = DynamicSearchPipeline()
        result = await pipeline.run(resume_path="cv.tex", location="Remote")
    """

    def __init__(
        self,
        max_pages_per_query: int = 5,
        max_jobs_per_query: int = 125,
        generate_cover_letters: bool = True,
        tailor_cvs: bool = True,
        headless: bool = False,
        database_session = None,
        platforms: Optional[List[str]] = None,
    ):
        self.max_pages = max_pages_per_query
        self.max_jobs = max_jobs_per_query
        self.generate_cover_letters = generate_cover_letters
        self.tailor_cvs = tailor_cvs
        self.headless = headless
        self._session = database_session
        self.platforms = platforms or ["linkedin"]
        
        # Lazy-loaded components
        self._llm_client = None
        self._bouncer = None
        self._cover_letter_gen = None
        self._original_latex = None
        self._run_id = None
        self._progress_callback: Optional[Callable[[str, str, float], None]] = None
        self._cancel_event = None

    @property
    def llm_client(self):
        if self._llm_client is None:
            from core.llm_client import create_llm_client
            self._llm_client = create_llm_client()
        return self._llm_client

    @property
    def bouncer(self):
        if self._bouncer is None:
            from bouncer.visa_rules import create_bouncer
            self._bouncer = create_bouncer()
        return self._bouncer

    @property
    def session(self):
        if self._session is None:
            from database.models import init_db
            from config.settings import settings
            init_db(settings.database_url)
            self._session = get_session()
        return self._session

    def _report_progress(self, stage: str, message: str, progress: float):
        """Send progress updates back to caller if callback supplied."""
        if not self._progress_callback:
            return
        try:
            self._progress_callback(stage, message, float(max(0.0, min(1.0, progress))))
        except Exception as exc:
            logger.debug(f"Progress callback failed: {exc}")

    def _ensure_not_cancelled(self):
        """Raise if a cancellation event was triggered."""
        if self._cancel_event and getattr(self._cancel_event, "is_set", lambda: False)():
            logger.info("[Pipeline] Cancellation requested - aborting run")
            raise asyncio.CancelledError("Pipeline cancelled")

    def _save_run_snapshot(
        self,
        resume_path: str,
        location: str,
        search_queries: List[str],
        parsed_resume: Dict[str, Any],
        suggested_titles: List[JobTitleSuggestion],
        all_jobs_count: int,
        eligible_jobs: List[JobMatch],
        rejected_count: int,
        duration_seconds: float,
    ) -> None:
        """Persist a snapshot so the UI can restore the run later."""
        if not self._run_id:
            return

        snapshot = {
            "version": 1,
            "run_id": self._run_id,
            "resume_path": resume_path,
            "resume_name": Path(resume_path).stem,
            "location": location,
            "selected_titles": list(search_queries),
            "parsed_resume": parsed_resume,
            "suggested_titles": [
                {
                    "title": t.title,
                    "relevance_score": float(t.relevance_score),
                    "matching_skills": list(t.matching_skills),
                    "reason": t.reason,
                }
                for t in suggested_titles
            ],
            "result": {
                "total_jobs_found": int(all_jobs_count),
                "rejected_count": int(rejected_count),
                "search_duration_seconds": float(duration_seconds),
                "eligible_jobs": [
                    {
                        "job_id": j.job_id,
                        "title": j.title,
                        "company": j.company,
                        "location": j.location,
                        "url": j.url,
                        "description": j.description,
                        "easy_apply": bool(j.easy_apply),
                        "match_score": float(j.match_score),
                        "match_reason": j.match_reason,
                        "search_query": j.search_query,
                        "cover_letter": j.cover_letter,
                        "tailored_cv_path": j.tailored_cv_path,
                    }
                    for j in eligible_jobs
                ],
            },
        }

        try:
            existing = self.session.query(RunSnapshot).filter(RunSnapshot.run_id == self._run_id).first()
            if existing:
                existing.snapshot_json = json.dumps(snapshot)
            else:
                self.session.add(RunSnapshot(run_id=self._run_id, snapshot_json=json.dumps(snapshot)))
            self.session.commit()
        except Exception as exc:
            self.session.rollback()
            logger.warning(f"Failed to save run snapshot: {exc}")

    async def run(
        self,
        resume_path: str,
        location: str = "Remote",
        custom_titles: Optional[List[str]] = None,
        max_titles: int = 5,
        progress_callback: Optional[Callable[[str, str, float], None]] = None,
        cancel_event = None,
    ) -> PipelineResult:
        """
        Run the full pipeline.

        Args:
            resume_path: Path to resume file (LaTeX)
            location: Location to search
            custom_titles: Optional custom job titles (skips suggestion)
            max_titles: Max number of job titles to search

        Returns:
            PipelineResult with all matched jobs
        """
        start_time = datetime.utcnow()
        self._progress_callback = progress_callback
        self._cancel_event = cancel_event
        self._report_progress("init", "Preparing pipeline run", 0.02)
        self._ensure_not_cancelled()

        try:
            # Create run record
            self._run = Run(
                resume_name=Path(resume_path).stem,
                location=location,
                search_queries=json.dumps(custom_titles or []),
                status="running",
                created_at=datetime.utcnow(),
            )
            self.session.add(self._run)
            self.session.commit()
            self._run_id = self._run.id
            logger.info(f"[Pipeline] Created run record: {self._run.id}")
            self._report_progress("init", "Run record created", 0.05)

            # Step 1: Parse resume
            logger.info(f"[Pipeline] Parsing resume: {resume_path}")
            parsed_resume = self._parse_resume(resume_path)
            logger.info(f"[Pipeline] Resume parsed for: {parsed_resume.get('name', 'Unknown')}")
            self._report_progress("parse_resume", f"Resume parsed for {parsed_resume.get('name', 'Unknown')}", 0.15)
            self._ensure_not_cancelled()

            # Step 2: Get job title suggestions (or use custom)
            if custom_titles:
                suggested_titles = [
                    JobTitleSuggestion(t, 1.0, [], "User specified")
                    for t in custom_titles
                ]
                search_queries = custom_titles
            else:
                logger.info("[Pipeline] Suggesting job titles from CV...")
                self._report_progress("job_suggestions", "Generating job title suggestions...", 0.2)
                suggester = JobSuggester(self.llm_client)
                suggested_titles = await suggester.suggest_from_resume_async(
                    parsed_resume, max_suggestions=max_titles
                )
                logger.info(f"[Pipeline] Suggested {len(suggested_titles)} job titles")
                search_queries = [s.title for s in suggested_titles]
                self._report_progress("job_suggestions", f"Prepared {len(suggested_titles)} search titles", 0.3)

            # Update run with actual search queries
            self._run.search_queries = json.dumps(search_queries[:max_titles])
            self.session.commit()

            # Step 3: Search LinkedIn with all titles in parallel
            search_queries = [s.title for s in suggested_titles[:max_titles]]
            logger.info(f"[Pipeline] Searching LinkedIn for: {search_queries}")
            self._report_progress("search", "Starting LinkedIn searches...", 0.35)

            all_jobs = await self._parallel_search(search_queries, location)
            logger.info(f"[Pipeline] Found {len(all_jobs)} total jobs")
            self._report_progress("search", f"Collected {len(all_jobs)} jobs", 0.6)
            self._ensure_not_cancelled()

            # Step 4: Filter with bouncer (CV fit + visa)
            logger.info("[Pipeline] Analyzing jobs with bouncer...")
            self._report_progress("filter", "Analyzing jobs with eligibility model...", 0.7)
            eligible_jobs, rejected_count = await self._filter_jobs(all_jobs, parsed_resume)
            logger.info(f"[Pipeline] {len(eligible_jobs)} eligible, {rejected_count} rejected")
            self._report_progress("filter", f"{len(eligible_jobs)} jobs passed filters", 0.8)
            self._ensure_not_cancelled()

            # Step 5: Generate cover letters for eligible jobs
            if self.generate_cover_letters and eligible_jobs:
                logger.info(f"[Pipeline] Generating cover letters for {len(eligible_jobs)} jobs...")
                self._report_progress("cover_letters", "Generating cover letters...", 0.85)
                await self._generate_cover_letters(eligible_jobs, parsed_resume)

            # Step 6: Tailor CVs for eligible jobs
            if self.tailor_cvs and eligible_jobs and self._original_latex:
                logger.info(f"[Pipeline] Tailoring CVs for {len(eligible_jobs)} jobs...")
                self._report_progress("tailor", "Tailoring CVs...", 0.92)
                await self._tailor_cvs(eligible_jobs, parsed_resume)

            duration = (datetime.utcnow() - start_time).total_seconds()

            # Update run record with final results
            if self._run:
                self._run.total_jobs_found = len(all_jobs)
                self._run.eligible_jobs_count = len(eligible_jobs)
                self._run.rejected_count = rejected_count
                self._run.search_duration_seconds = duration
                self._run.status = "completed"
                self._run.completed_at = datetime.utcnow()
                self.session.commit()
                logger.info(f"[Pipeline] Updated run record {self._run.id} with results")

            result = PipelineResult(
                resume_name=parsed_resume.get("name", "Unknown"),
                suggested_titles=suggested_titles,
                total_jobs_found=len(all_jobs),
                eligible_jobs=eligible_jobs,
                rejected_count=rejected_count,
                search_duration_seconds=duration,
            )

            self._save_run_snapshot(
                resume_path=resume_path,
                location=location,
                search_queries=search_queries,
                parsed_resume=parsed_resume,
                suggested_titles=suggested_titles,
                all_jobs_count=len(all_jobs),
                eligible_jobs=eligible_jobs,
                rejected_count=rejected_count,
                duration_seconds=duration,
            )

            self._report_progress("completed", "Search completed", 1.0)
            return result
        finally:
            self._progress_callback = None
            self._cancel_event = None

    def _parse_resume(self, resume_path: str) -> Dict[str, Any]:
        """Parse resume file and store original LaTeX if available."""
        path = Path(resume_path)

        if path.suffix == ".tex":
            from resume.latex_parser import parse_resume
            # Store original LaTeX for tailoring
            with open(path, "r") as f:
                self._original_latex = f.read()
            return parse_resume(str(path)).to_dict()
        elif path.suffix == ".json":
            import json
            with open(path) as f:
                return json.load(f)
        else:
            raise ValueError(f"Unsupported resume format: {path.suffix}")

    def _save_job_to_database(self, job_data: Dict[str, Any], decision) -> Job:
        """
        Save job to database and associate with current run.

        Args:
            job_data: Job dict from scraper
            decision: Bouncer decision object

        Returns:
            Job database record
        """
        # Check if job already exists by URL
        existing = self.session.query(Job).filter(Job.url == job_data.get("url")).first()
        if existing:
            job = existing
        else:
            # Create new job record
            job = Job(
                platform=job_data.get("platform", "linkedin"),
                platform_job_id=job_data.get("id", ""),
                url=job_data.get("url", ""),
                title=job_data.get("title", ""),
                company=job_data.get("company", ""),
                location=job_data.get("location", "Remote"),
                description=job_data.get("description", ""),
                requirements="",  # Not available from scraper
                salary=job_data.get("salary", ""),
                posted_date=None,  # Not available
                discovered_date=datetime.utcnow(),
                is_easy_apply=job_data.get("easy_apply", False),
                is_remote="remote" in job_data.get("location", "").lower(),
            )
            self.session.add(job)

        # Update bouncer analysis
        job.bouncer_eligible = decision.eligible
        job.bouncer_confidence = decision.confidence
        job.bouncer_reason = decision.reason
        job.bouncer_method = "llm"  # Assuming LLM bouncer
        job.bouncer_analyzed_at = datetime.utcnow()

        self.session.commit()

        # Create association with run if not already exists
        if self._run_id:
            existing_assoc = self.session.query(RunJob).filter(
                RunJob.run_id == self._run_id,
                RunJob.job_id == job.id
            ).first()
            if not existing_assoc:
                run_job = RunJob(run_id=self._run_id, job_id=job.id)
                self.session.add(run_job)
                self.session.commit()

        return job

    async def _parallel_search(
        self,
        queries: List[str],
        location: str,
    ) -> List[Dict[str, Any]]:
        """Search selected platforms with multiple queries."""
        import random
        from platforms.linkedin_fast import LinkedInFastScraper
        from config.platforms import get_platform_config

        selected_platforms = [p.lower() for p in (self.platforms or ["linkedin"])]

        all_jobs: List[Dict[str, Any]] = []
        seen_urls: set[str] = set()

        total_queries = max(len(queries), 1)

        async def search_linkedin() -> List[Dict[str, Any]]:
            scraper = LinkedInFastScraper(headless=self.headless)
            jobs_out: List[Dict[str, Any]] = []
            try:
                await scraper.start()
                for i, query in enumerate(queries):
                    self._ensure_not_cancelled()
                    if i > 0:
                        delay = random.uniform(20, 40)
                        logger.info(f"[Pipeline] Waiting {delay:.0f}s before next LinkedIn search (rate limit)...")
                        await asyncio.sleep(delay)

                    self._report_progress(
                        "search",
                        f"LinkedIn: '{query}' ({i+1}/{len(queries)})",
                        0.35 + (i / total_queries) * 0.2,
                    )

                    jobs = []
                    for attempt in range(3):
                        try:
                            jobs = await scraper.search_jobs(
                                query=query,
                                location=location,
                                max_jobs=self.max_jobs // max(len(queries), 1),
                                max_pages=self.max_pages,
                                get_details=True,
                            )
                            break
                        except Exception as e:
                            logger.warning(f"[Pipeline] LinkedIn search attempt {attempt + 1} failed: {e}")
                            if attempt < 2:
                                wait_time = 30 * (attempt + 1)
                                await asyncio.sleep(wait_time)

                    for job in jobs:
                        job["platform"] = "linkedin"
                        job_id = job.get("id", "")
                        job["id"] = f"linkedin_{job_id}" if job_id and not str(job_id).startswith("linkedin_") else job_id
                        job["search_query"] = query
                        jobs_out.append(job)
            finally:
                await scraper.stop()

            return jobs_out

        async def search_indeed() -> List[Dict[str, Any]]:
            from platforms.indeed_fast import IndeedFastScraper

            cfg = get_platform_config("indeed")
            scraper = IndeedFastScraper(headless=self.headless, base_url=cfg.base_url)
            jobs_out: List[Dict[str, Any]] = []
            try:
                await scraper.start()
                for i, query in enumerate(queries):
                    self._ensure_not_cancelled()
                    if i > 0:
                        delay = random.uniform(8, 15)
                        logger.info(f"[Pipeline] Waiting {delay:.0f}s before next Indeed search...")
                        await asyncio.sleep(delay)

                    self._report_progress(
                        "search",
                        f"Indeed: '{query}' ({i+1}/{len(queries)})",
                        0.55 + (i / total_queries) * 0.2,
                    )

                    jobs = await scraper.search_jobs(
                        query=query,
                        location=location,
                        max_jobs=self.max_jobs // max(len(queries), 1),
                        max_pages=min(self.max_pages, 3),
                        get_details=True,
                    )
                    for job in jobs:
                        job["platform"] = "indeed"
                        job["search_query"] = query
                        jobs_out.append(job)
            finally:
                await scraper.stop()

            return jobs_out

        tasks = []
        if "linkedin" in selected_platforms:
            tasks.append(search_linkedin())
        if "indeed" in selected_platforms:
            tasks.append(search_indeed())

        results = await asyncio.gather(*tasks, return_exceptions=True)
        for res in results:
            if isinstance(res, Exception):
                logger.warning(f"[Pipeline] Platform search failed: {res}")
                continue
            for job in res:
                url = job.get("url", "")
                if not url or url in seen_urls:
                    continue
                seen_urls.add(url)
                all_jobs.append(job)

        self._report_progress("search", f"Search complete ({len(all_jobs)} unique jobs)", 0.6)
        return all_jobs

    async def _filter_jobs(
        self,
        jobs: List[Dict[str, Any]],
        resume: Dict[str, Any],
    ) -> tuple:
        """Filter jobs with bouncer."""
        eligible = []
        rejected = 0

        for job in jobs:
            job_data = {
                "title": job.get("title", ""),
                "company": job.get("company", ""),
                "location": job.get("location", "Remote"),
                "description": job.get("description", ""),
            }

            decision = await self.bouncer.check_async(job_data)

            # Save job to database with bouncer decision (model justification)
            try:
                self._save_job_to_database(job, decision)
            except Exception as e:
                logger.warning(f"Failed to save job to database: {e}")

            if decision.eligible:
                eligible.append(JobMatch(
                    job_id=job["id"],
                    title=job.get("title", ""),
                    company=job.get("company", ""),
                    location=job.get("location", "Remote"),
                    url=job["url"],
                    description=job.get("description", "")[:1000],
                    easy_apply=job.get("easy_apply", False),
                    match_score=decision.confidence,
                    match_reason=decision.reason,
                    search_query=job.get("search_query", ""),
                ))
            else:
                rejected += 1

        return eligible, rejected

    async def _generate_cover_letters(
        self,
        jobs: List[JobMatch],
        resume: Dict[str, Any],
    ):
        """Generate cover letters for matched jobs."""
        from cover_letter.generator import CoverLetterGenerator, CoverLetterVariant

        generator = CoverLetterGenerator(self.llm_client, resume)

        for job in jobs[:10]:  # Limit to 10 cover letters
            try:
                job_data = {
                    "title": job.title,
                    "company": job.company,
                    "description": job.description,
                }
                result = await generator.generate_async(job_data, CoverLetterVariant.STANDARD)
                job.cover_letter = result.content
            except Exception as e:
                logger.warning(f"Failed to generate cover letter for {job.title}: {e}")

    async def _tailor_cvs(
        self,
        jobs: List[JobMatch],
        resume: Dict[str, Any],
    ):
        """Tailor CVs for matched jobs using LLM analysis."""
        from resume.resume_tailor import ResumeTailor

        if not self._original_latex:
            logger.warning("No original LaTeX content available for tailoring")
            return

        tailor = ResumeTailor(self.llm_client, self._original_latex, resume)
        output_dir = Path("data/tailored_cvs")
        output_dir.mkdir(parents=True, exist_ok=True)

        for job in jobs[:10]:  # Limit to 10 tailored CVs
            try:
                # Extract requirements from job description
                requirements = self._extract_requirements(job.description)

                # Use LLM-enhanced tailoring
                result = await tailor.tailor_with_llm(
                    job_title=job.title,
                    job_description=job.description,
                    requirements=requirements,
                )

                # Save tailored CV
                safe_company = "".join(c if c.isalnum() else "_" for c in job.company[:20])
                safe_title = "".join(c if c.isalnum() else "_" for c in job.title[:30])
                filename = f"cv_{safe_company}_{safe_title}_{job.job_id[:8]}.tex"
                output_path = output_dir / filename

                with open(output_path, "w") as f:
                    f.write(result.tailored_latex)

                job.tailored_cv_path = str(output_path)
                logger.info(f"Tailored CV saved: {output_path}")

                # Auto-compile to PDF
                pdf_path = compile_latex_to_pdf(str(output_path))
                if pdf_path:
                    logger.info(f"PDF generated: {pdf_path}")

                # Save tailored CV record to database
                try:
                    # Find the job database record
                    platform = "indeed" if str(job.job_id).startswith("indeed_") else "linkedin"
                    db_job = self.session.query(Job).filter(
                        Job.platform == platform,
                        Job.platform_job_id == job.job_id
                    ).first()
                    if db_job and self._run_id:
                        # Read LaTeX content
                        with open(output_path, "r") as f:
                            latex_content = f.read()

                        # Check if tailored CV with this path already exists
                        existing_cv = self.session.query(TailoredCV).filter(
                            TailoredCV.file_path == str(output_path)
                        ).first()
                        
                        if existing_cv:
                            # Update existing record
                            existing_cv.latex_content = latex_content
                            existing_cv.pdf_path = str(pdf_path) if pdf_path else None
                            existing_cv.run_id = self._run_id
                            existing_cv.job_id = db_job.id
                            logger.info(f"Updated existing tailored CV record for job {db_job.id}")
                        else:
                            # Create new record
                            tailored_cv = TailoredCV(
                                run_id=self._run_id,
                                job_id=db_job.id,
                                file_path=str(output_path),
                                latex_content=latex_content,
                                pdf_path=str(pdf_path) if pdf_path else None,
                                created_at=datetime.utcnow()
                            )
                            self.session.add(tailored_cv)
                            logger.info(f"Saved tailored CV record to database for job {db_job.id}")
                        
                        self.session.commit()
                except Exception as e:
                    self.session.rollback()  # Recover from any constraint errors
                    logger.warning(f"Failed to save tailored CV to database: {e}")

            except Exception as e:
                logger.warning(f"Failed to tailor CV for {job.title}: {e}")

    def _extract_requirements(self, description: str) -> List[str]:
        """Extract key requirements from job description."""
        requirements = []

        # Split into sentences/bullet points
        lines = description.replace("\n", ". ").split(". ")

        # Look for requirement-like patterns
        requirement_keywords = [
            "experience", "required", "must have", "proficient",
            "knowledge of", "familiar with", "skills", "ability to",
            "years", "degree", "bachelor", "master"
        ]

        for line in lines:
            line = line.strip()
            if len(line) > 20:
                line_lower = line.lower()
                if any(kw in line_lower for kw in requirement_keywords):
                    requirements.append(line[:200])

        return requirements[:15]  # Limit to top 15 requirements


async def run_pipeline(
    resume_path: str,
    location: str = "Remote",
    titles: Optional[List[str]] = None,
    progress_callback: Optional[Callable[[str, str, float], None]] = None,
    cancel_event = None,
) -> PipelineResult:
    """Convenience function to run the pipeline."""
    pipeline = DynamicSearchPipeline()
    return await pipeline.run(
        resume_path,
        location,
        custom_titles=titles,
        progress_callback=progress_callback,
        cancel_event=cancel_event,
    )


# CLI test
if __name__ == "__main__":
    import sys

    async def main():
        resume_path = sys.argv[1] if len(sys.argv) > 1 else "data/resume_faangpath.tex"
        location = sys.argv[2] if len(sys.argv) > 2 else "Remote"

        print(f"\n{'='*60}")
        print("DYNAMIC SEARCH PIPELINE")
        print(f"{'='*60}")
        print(f"Resume: {resume_path}")
        print(f"Location: {location}\n")

        pipeline = DynamicSearchPipeline(
            max_pages_per_query=3,
            generate_cover_letters=False,  # Skip for speed in test
            tailor_cvs=False,  # Skip for speed in test
        )

        result = await pipeline.run(resume_path, location, max_titles=3)

        print(f"\n{'='*60}")
        print("RESULTS")
        print(f"{'='*60}")
        print(f"Candidate: {result.resume_name}")
        print(f"Duration: {result.search_duration_seconds:.1f}s")
        print(f"\nSuggested Titles:")
        for t in result.suggested_titles:
            print(f"  - {t.title} ({t.relevance_score:.0%})")

        print(f"\nJobs Found: {result.total_jobs_found}")
        print(f"Eligible: {len(result.eligible_jobs)}")
        print(f"Rejected: {result.rejected_count}")

        print(f"\nTop Eligible Jobs:")
        for i, job in enumerate(result.eligible_jobs[:10], 1):
            print(f"\n{i}. {job.title}")
            print(f"   Company: {job.company}")
            print(f"   Match: {job.match_score:.0%}")
            print(f"   Query: {job.search_query}")
            print(f"   URL: {job.url}")
            if job.tailored_cv_path:
                print(f"   Tailored CV: {job.tailored_cv_path}")
            if job.cover_letter:
                print(f"   Cover Letter: [Generated]")

    asyncio.run(main())
