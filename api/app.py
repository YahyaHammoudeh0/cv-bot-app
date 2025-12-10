"""FastAPI backend for CV Bot UI."""

import asyncio
import logging
from typing import List, Optional
from pathlib import Path
from datetime import datetime

from fastapi import FastAPI, HTTPException, UploadFile, File, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="CV Bot API",
    description="Automated job search and application system",
    version="1.0.0",
)

# CORS for frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Configure for production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# In-memory state (use Redis/DB in production)
sessions = {}


# ============ Models ============

class ResumeUploadResponse(BaseModel):
    session_id: str
    name: str
    email: str
    skills: List[str]
    suggested_titles: List[dict]


class SearchRequest(BaseModel):
    session_id: str
    job_titles: List[str]
    location: str = "Remote"
    max_pages: int = 5


class SearchStatus(BaseModel):
    session_id: str
    status: str  # "pending", "searching", "filtering", "complete", "error"
    progress: int  # 0-100
    jobs_found: int
    eligible_jobs: int
    message: str


class JobMatch(BaseModel):
    job_id: str
    title: str
    company: str
    location: str
    url: str
    match_score: float
    match_reason: str
    easy_apply: bool
    cover_letter: Optional[str] = None
    tailored_cv_path: Optional[str] = None


class SearchResult(BaseModel):
    session_id: str
    total_found: int
    eligible_count: int
    rejected_count: int
    jobs: List[JobMatch]
    duration_seconds: float


# ============ Endpoints ============

@app.get("/")
async def root():
    """Health check."""
    return {"status": "ok", "service": "CV Bot API", "version": "1.0.0"}


@app.post("/upload-resume", response_model=ResumeUploadResponse)
async def upload_resume(file: UploadFile = File(...)):
    """
    Upload and parse a resume.

    Returns suggested job titles based on CV analysis.
    """
    import uuid

    # Save uploaded file
    session_id = str(uuid.uuid4())[:8]
    upload_dir = Path("data/uploads")
    upload_dir.mkdir(parents=True, exist_ok=True)

    file_path = upload_dir / f"{session_id}_{file.filename}"

    content = await file.read()
    with open(file_path, "wb") as f:
        f.write(content)

    # Parse resume
    try:
        if file.filename.endswith(".tex"):
            from resume.latex_parser import parse_resume
            parsed = parse_resume(str(file_path)).to_dict()
        elif file.filename.endswith(".json"):
            import json
            parsed = json.loads(content.decode())
        else:
            raise HTTPException(400, "Unsupported file format. Use .tex or .json")
    except Exception as e:
        raise HTTPException(400, f"Failed to parse resume: {str(e)}")

    # Get job title suggestions
    try:
        from pipeline.job_suggester import JobSuggester
        from core.llm_client import create_llm_client

        llm = create_llm_client()
        suggester = JobSuggester(llm)
        suggestions = suggester.suggest_from_resume(parsed, max_suggestions=8)

        suggested_titles = [
            {
                "title": s.title,
                "relevance": s.relevance_score,
                "skills": s.matching_skills,
                "reason": s.reason,
            }
            for s in suggestions
        ]
    except Exception as e:
        logger.warning(f"Job suggestion failed: {e}")
        suggested_titles = []

    # Extract all skills
    all_skills = []
    for skills in parsed.get("skills", {}).values():
        all_skills.extend(skills)

    # Store session
    sessions[session_id] = {
        "resume_path": str(file_path),
        "parsed_resume": parsed,
        "suggested_titles": suggested_titles,
        "search_status": None,
        "search_result": None,
    }

    return ResumeUploadResponse(
        session_id=session_id,
        name=parsed.get("name", "Unknown"),
        email=parsed.get("email", ""),
        skills=all_skills[:20],
        suggested_titles=suggested_titles,
    )


@app.post("/start-search")
async def start_search(request: SearchRequest, background_tasks: BackgroundTasks):
    """
    Start a job search with selected titles.

    Returns immediately, search runs in background.
    Use /search-status to check progress.
    """
    session = sessions.get(request.session_id)
    if not session:
        raise HTTPException(404, "Session not found. Upload resume first.")

    # Initialize status
    session["search_status"] = SearchStatus(
        session_id=request.session_id,
        status="pending",
        progress=0,
        jobs_found=0,
        eligible_jobs=0,
        message="Starting search...",
    )

    # Run search in background
    background_tasks.add_task(
        _run_search,
        request.session_id,
        request.job_titles,
        request.location,
        request.max_pages,
    )

    return {"session_id": request.session_id, "message": "Search started"}


async def _run_search(
    session_id: str,
    job_titles: List[str],
    location: str,
    max_pages: int,
):
    """Background task to run the search pipeline."""
    session = sessions.get(session_id)
    if not session:
        return

    status = session["search_status"]

    try:
        status.status = "searching"
        status.message = f"Searching LinkedIn for {len(job_titles)} job titles..."

        from pipeline.dynamic_search import DynamicSearchPipeline

        pipeline = DynamicSearchPipeline(
            max_pages_per_query=max_pages,
            generate_cover_letters=True,
        )

        result = await pipeline.run(
            resume_path=session["resume_path"],
            location=location,
            custom_titles=job_titles,
        )

        # Store result
        session["search_result"] = SearchResult(
            session_id=session_id,
            total_found=result.total_jobs_found,
            eligible_count=len(result.eligible_jobs),
            rejected_count=result.rejected_count,
            jobs=[
                JobMatch(
                    job_id=j.job_id,
                    title=j.title,
                    company=j.company,
                    location=j.location,
                    url=j.url,
                    match_score=j.match_score,
                    match_reason=j.match_reason,
                    easy_apply=j.easy_apply,
                    cover_letter=j.cover_letter,
                    tailored_cv_path=j.tailored_cv_path,
                )
                for j in result.eligible_jobs
            ],
            duration_seconds=result.search_duration_seconds,
        )

        status.status = "complete"
        status.progress = 100
        status.jobs_found = result.total_jobs_found
        status.eligible_jobs = len(result.eligible_jobs)
        status.message = f"Found {len(result.eligible_jobs)} matching jobs!"

    except Exception as e:
        logger.error(f"Search failed: {e}")
        status.status = "error"
        status.message = f"Search failed: {str(e)[:100]}"


@app.get("/search-status/{session_id}", response_model=SearchStatus)
async def get_search_status(session_id: str):
    """Get the current status of a search."""
    session = sessions.get(session_id)
    if not session:
        raise HTTPException(404, "Session not found")

    if not session.get("search_status"):
        raise HTTPException(400, "No search started for this session")

    return session["search_status"]


@app.get("/search-results/{session_id}", response_model=SearchResult)
async def get_search_results(session_id: str):
    """Get the results of a completed search."""
    session = sessions.get(session_id)
    if not session:
        raise HTTPException(404, "Session not found")

    if not session.get("search_result"):
        raise HTTPException(400, "Search not complete or no results")

    return session["search_result"]


@app.get("/linkedin-login-url")
async def get_linkedin_login_url():
    """
    Get URL to open LinkedIn login in browser.

    The frontend should open this in a popup/new tab for user to login.
    Session is stored in browser profile.
    """
    return {
        "url": "https://www.linkedin.com/login",
        "instructions": "Login to LinkedIn in the popup window. Your session will be saved.",
    }


@app.post("/check-linkedin-session")
async def check_linkedin_session():
    """Check if LinkedIn session is valid."""
    from pathlib import Path

    profile_dir = Path("data/browser_profile/Default")
    cookies_file = profile_dir / "Cookies"

    if cookies_file.exists():
        # Check if cookies file was modified recently
        import time
        mtime = cookies_file.stat().st_mtime
        age_hours = (time.time() - mtime) / 3600

        return {
            "logged_in": True,
            "session_age_hours": round(age_hours, 1),
            "message": "LinkedIn session found",
        }
    else:
        return {
            "logged_in": False,
            "message": "No LinkedIn session. Please login first.",
        }


# ============ Run Server ============

if __name__ == "__main__":
    import uvicorn

    print("\n" + "=" * 60)
    print("CV BOT API SERVER")
    print("=" * 60)
    print("\nStarting server at http://localhost:8000")
    print("API docs at http://localhost:8000/docs")
    print("\nPress Ctrl+C to stop\n")

    uvicorn.run(app, host="0.0.0.0", port=8000)
