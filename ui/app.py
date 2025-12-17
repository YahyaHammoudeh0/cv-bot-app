"""Simple Streamlit UI for CV Bot."""

import streamlit as st
import asyncio
import sys
import threading
import queue
import time
import uuid
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

# Database imports
from database.models import init_db, get_session, Run, Job, TailoredCV, RunSnapshot, UserProfile, WorkAuthorization, LearnedAnswer
from config.settings import settings
import hashlib

st.set_page_config(
    page_title="CV Bot",
    page_icon="📄",
    layout="wide",
)

# Custom CSS for better styling
st.markdown("""
<style>
    .job-card {
        background-color: #f0f2f6;
        border-radius: 10px;
        padding: 15px;
        margin: 10px 0;
    }
    .match-score {
        font-size: 24px;
        font-weight: bold;
        color: #1f77b4;
    }
    .stProgress > div > div > div > div {
        background-color: #1f77b4;
    }
</style>
""", unsafe_allow_html=True)

# Initialize session state
if "step" not in st.session_state:
    st.session_state.step = 1
if "parsed_resume" not in st.session_state:
    st.session_state.parsed_resume = None
if "suggested_titles" not in st.session_state:
    st.session_state.suggested_titles = []
if "selected_titles" not in st.session_state:
    st.session_state.selected_titles = []
if "search_results" not in st.session_state:
    st.session_state.search_results = None
if "linkedin_logged_in" not in st.session_state:
    st.session_state.linkedin_logged_in = False
if "api_key" not in st.session_state:
    st.session_state.api_key = ""
if "show_history" not in st.session_state:
    st.session_state.show_history = False
if "show_profile" not in st.session_state:
    st.session_state.show_profile = False
if "user_profile_id" not in st.session_state:
    st.session_state.user_profile_id = None
if "search_task" not in st.session_state:
    st.session_state.search_task = None
if "search_error" not in st.session_state:
    st.session_state.search_error = None


def check_linkedin_session():
    """Check if LinkedIn session exists."""
    from utils.browser_profile import get_profile_dir
    profile_dir = get_profile_dir("linkedin") / "Default"
    cookies_file = profile_dir / "Cookies"
    return cookies_file.exists()

def check_indeed_session():
    """Best-effort check if an Indeed session may exist (same browser profile)."""
    from utils.browser_profile import get_profile_dir
    profile_dir = get_profile_dir("indeed") / "Default"
    cookies_file = profile_dir / "Cookies"
    return cookies_file.exists()

def _open_manual_browser_login(url: str) -> None:
    """
    Open a real browser (not Playwright-driven) using the same persistent profile.

    This reduces the chance of Cloudflare blocking the login flow.
    """
    import subprocess

    profile_dir = Path("data/browser_profile").absolute()
    profile_dir.mkdir(parents=True, exist_ok=True)

    chrome = None
    for candidate in ["google-chrome", "chromium", "chromium-browser"]:
        if subprocess.call(["bash", "-lc", f"command -v {candidate} >/dev/null 2>&1"]) == 0:
            chrome = candidate
            break

    if chrome:
        subprocess.Popen(
            [
                chrome,
                f"--user-data-dir={profile_dir}",
                "--profile-directory=Default",
                "--new-window",
                url,
            ]
        )
        return

    subprocess.Popen(["xdg-open", url])

def _open_manual_browser_login_for_platform(platform: str, url: str) -> None:
    """Open Chrome with the platform's dedicated profile."""
    import subprocess
    from utils.browser_profile import get_profile_dir

    profile_dir = get_profile_dir(platform).absolute()
    profile_dir.mkdir(parents=True, exist_ok=True)

    chrome = None
    for candidate in ["google-chrome", "chromium", "chromium-browser"]:
        if subprocess.call(["bash", "-lc", f"command -v {candidate} >/dev/null 2>&1"]) == 0:
            chrome = candidate
            break

    if chrome:
        subprocess.Popen(
            [
                chrome,
                f"--user-data-dir={profile_dir}",
                "--profile-directory=Default",
                "--new-window",
                url,
            ]
        )
        return

    subprocess.Popen(["xdg-open", url])

def _platform_from_job(job_id: str, url: str) -> str:
    if job_id:
        job_id = str(job_id)
        if job_id.startswith("indeed_"):
            return "indeed"
        if job_id.startswith("linkedin_"):
            return "linkedin"
    url = url or ""
    if "indeed." in url:
        return "indeed"
    if "linkedin.com" in url:
        return "linkedin"
    return "unknown"


def parse_resume(file_content: bytes, filename: str) -> dict:
    """Parse uploaded resume and convert to LaTeX if needed."""
    # Save file temporarily
    upload_dir = Path("data/uploads")
    upload_dir.mkdir(parents=True, exist_ok=True)

    file_path = upload_dir / filename
    with open(file_path, "wb") as f:
        f.write(file_content)

    # Parse based on type
    if filename.endswith(".tex"):
        from resume.latex_parser import parse_resume as parse_latex
        parsed = parse_latex(str(file_path))
        return parsed.to_dict(), str(file_path), None
    elif filename.endswith(".pdf"):
        # Parse PDF and generate LaTeX
        from resume.pdf_parser import parse_pdf_resume
        from resume.latex_generator import generate_latex_resume

        parsed = parse_pdf_resume(str(file_path))
        parsed_dict = parsed.to_dict()

        # Generate LaTeX from parsed data
        latex_filename = filename.replace(".pdf", ".tex")
        latex_path = upload_dir / latex_filename
        latex_content = generate_latex_resume(parsed_dict, str(latex_path))

        return parsed_dict, str(latex_path), latex_content
    elif filename.endswith(".json"):
        import json
        return json.loads(file_content.decode()), str(file_path), None
    else:
        raise ValueError("Unsupported format. Use .pdf, .tex, or .json")

def _save_uploaded_pdf(uploaded, target_path: Path) -> str:
    target_path.parent.mkdir(parents=True, exist_ok=True)
    with open(target_path, "wb") as f:
        f.write(uploaded.getbuffer())
    return str(target_path)

def _get_applicant_data_from_db_or_settings() -> dict:
    """Get applicant data for form filling (best-effort)."""
    try:
        session = get_session()
        profile = session.query(UserProfile).order_by(UserProfile.updated_at.desc()).first()
        session.close()
        if profile and (profile.email or profile.phone or profile.name):
            return {
                "name": profile.name or "",
                "email": profile.email or "",
                "phone": profile.phone or "",
                "linkedin": profile.linkedin_url or "",
                "address": profile.address or "",
            }
    except Exception:
        pass

    try:
        return settings.applicant_data
    except Exception:
        return {}


def _result_from_snapshot(snapshot: dict):
    """Reconstruct PipelineResult/JobMatch from a stored snapshot blob."""
    from pipeline.dynamic_search import PipelineResult, JobMatch
    from pipeline.job_suggester import JobTitleSuggestion

    suggested_titles = [
        JobTitleSuggestion(
            title=item.get("title", ""),
            relevance_score=float(item.get("relevance_score", 0.0)),
            matching_skills=list(item.get("matching_skills", [])),
            reason=item.get("reason", ""),
        )
        for item in snapshot.get("suggested_titles", []) or []
    ]

    result = snapshot.get("result", {}) or {}
    eligible_jobs = [
        JobMatch(
            job_id=item.get("job_id", ""),
            title=item.get("title", ""),
            company=item.get("company", ""),
            location=item.get("location", ""),
            url=item.get("url", ""),
            description=item.get("description", ""),
            easy_apply=bool(item.get("easy_apply", False)),
            match_score=float(item.get("match_score", 0.0)),
            match_reason=item.get("match_reason", ""),
            search_query=item.get("search_query", ""),
            cover_letter=item.get("cover_letter"),
            tailored_cv_path=item.get("tailored_cv_path"),
        )
        for item in result.get("eligible_jobs", []) or []
    ]

    return PipelineResult(
        resume_name=snapshot.get("parsed_resume", {}).get("name", snapshot.get("resume_name", "Unknown")),
        suggested_titles=suggested_titles,
        total_jobs_found=int(result.get("total_jobs_found", 0)),
        eligible_jobs=eligible_jobs,
        rejected_count=int(result.get("rejected_count", 0)),
        search_duration_seconds=float(result.get("search_duration_seconds", 0.0)),
    )


def get_job_suggestions(parsed_resume: dict) -> list:
    """Get job title suggestions from resume."""
    from pipeline.job_suggester import JobSuggester
    from core.llm_client import create_llm_client

    llm = create_llm_client()
    suggester = JobSuggester(llm)
    return suggester.suggest_from_resume(parsed_resume, max_suggestions=8)


async def run_search(
    resume_path: str,
    titles: list,
    location: str,
    platforms: list,
    progress_callback=None,
    cancel_event=None,
):
    """Run the search pipeline."""
    from pipeline.dynamic_search import DynamicSearchPipeline

    pipeline = DynamicSearchPipeline(
        max_pages_per_query=3,  # 3 pages = ~75 jobs per search query (conservative to avoid rate limit)
        generate_cover_letters=True,
        tailor_cvs=True,
        platforms=platforms or ["linkedin"],
    )

    return await pipeline.run(
        resume_path=resume_path,
        location=location,
        custom_titles=titles,
        max_titles=len(titles),
        progress_callback=progress_callback,
        cancel_event=cancel_event,
    )


def start_background_search(resume_path: str, titles: list, location: str, platforms: list):
    """Kick off the async search pipeline in a background thread."""
    if st.session_state.get("search_task") and st.session_state.search_task.get("status") in {"running", "queued", "cancelling"}:
        return

    progress_queue: queue.Queue = queue.Queue()
    cancel_event = threading.Event()
    task_id = str(uuid.uuid4())

    task = {
        "id": task_id,
        "status": "queued",
        "progress": 0.02,
        "message": "Queued search...",
        "queue": progress_queue,
        "log": [],
        "started_at": time.time(),
        "cancel_event": cancel_event,
        "platforms": platforms,
    }
    st.session_state.search_task = task
    st.session_state.search_error = None

    def progress_callback(stage: str, message: str, progress_value: float):
        progress_queue.put({
            "type": "progress",
            "stage": stage,
            "message": message,
            "progress": float(progress_value),
            "timestamp": time.time(),
        })

    def worker():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            result = loop.run_until_complete(
                run_search(
                    resume_path,
                    titles,
                    location,
                    platforms,
                    progress_callback=progress_callback,
                    cancel_event=cancel_event,
                )
            )
            progress_queue.put({
                "type": "result",
                "result": result,
                "timestamp": time.time(),
            })
        except asyncio.CancelledError:
            progress_queue.put({"type": "cancelled", "timestamp": time.time()})
        except Exception as exc:  # pylint: disable=broad-except
            progress_queue.put({
                "type": "error",
                "error": str(exc),
                "timestamp": time.time(),
            })
        finally:
            loop.close()

    thread = threading.Thread(target=worker, name=f"search-{task_id[:6]}", daemon=True)
    thread.start()
    task["thread"] = thread


def process_search_updates():
    """Drain progress queue and sync status into session state."""
    task = st.session_state.get("search_task")
    if not task:
        return

    progress_queue: queue.Queue = task.get("queue")
    if not progress_queue:
        return

    while True:
        try:
            update = progress_queue.get_nowait()
        except queue.Empty:
            break

        update_type = update.get("type")
        if update_type == "progress":
            task["status"] = "running"
            task["progress"] = update.get("progress", task.get("progress", 0.0))
            task["message"] = update.get("message", task.get("message", ""))
            task["last_update"] = update.get("timestamp", time.time())
            task.setdefault("log", []).append({
                "timestamp": update.get("timestamp", time.time()),
                "stage": update.get("stage"),
                "message": task["message"],
                "progress": task["progress"],
            })
        elif update_type == "result":
            st.session_state.search_results = update.get("result")
            st.session_state.search_task = None
            st.session_state.search_error = None
            st.session_state.step = 4
            st.rerun()
            return
        elif update_type == "error":
            task["status"] = "error"
            task["error"] = update.get("error", "Search failed")
            st.session_state.search_error = task["error"]
        elif update_type == "cancelled":
            task["status"] = "cancelled"
            st.session_state.search_error = "Search cancelled"


def cancel_current_search():
    """Signal the background worker to cancel."""
    task = st.session_state.get("search_task")
    if not task:
        return
    cancel_event = task.get("cancel_event")
    if cancel_event and not cancel_event.is_set():
        cancel_event.set()
        task["status"] = "cancelling"
        task.setdefault("log", []).append({
            "timestamp": time.time(),
            "stage": "cancel",
            "message": "Cancellation requested",
            "progress": task.get("progress", 0.0),
        })


# Keep background task status in sync each rerun
process_search_updates()
def show_file_based_history():
    """Fallback history view showing tailored CV files."""
    tailored_dir = Path("data/tailored_cvs")
    if tailored_dir.exists():
        tex_files = sorted(tailored_dir.glob("*.tex"), key=lambda x: x.stat().st_mtime, reverse=True)

        if tex_files:
            st.success(f"Found {len(tex_files)} tailored CVs")

            for tex_file in tex_files:
                pdf_file = tex_file.with_suffix('.pdf')

                # Parse filename for display
                name_parts = tex_file.stem.replace("cv_", "").split("_")
                display_name = " ".join(name_parts[:-1]) if len(name_parts) > 1 else tex_file.stem
                job_id = name_parts[-1] if name_parts else ""

                with st.expander(f"{display_name[:50]}... ({job_id})"):
                    col1, col2 = st.columns(2)

                    # LaTeX download
                    with col1:
                        with open(tex_file, "r") as f:
                            tex_content = f.read()
                        st.download_button(
                            "Download LaTeX",
                            tex_content,
                            file_name=tex_file.name,
                            key=f"hist_tex_{tex_file.stem}"
                        )

                    # PDF download
                    with col2:
                        if pdf_file.exists():
                            with open(pdf_file, "rb") as f:
                                pdf_content = f.read()
                            st.download_button(
                                "Download PDF",
                                pdf_content,
                                file_name=pdf_file.name,
                                mime="application/pdf",
                                key=f"hist_pdf_{tex_file.stem}"
                            )
                        else:
                            if st.button("Generate PDF", key=f"hist_gen_{tex_file.stem}"):
                                from resume.latex_generator import compile_latex_to_pdf
                                with st.spinner("Compiling..."):
                                    result = compile_latex_to_pdf(str(tex_file))
                                    if result:
                                        st.success("Done!")
                                        st.rerun()
                                    else:
                                        st.error("Failed")

                    # Show modification time
                    from datetime import datetime
                    mtime = datetime.fromtimestamp(tex_file.stat().st_mtime)
                    st.caption(f"Created: {mtime.strftime('%Y-%m-%d %H:%M')}")
        else:
            st.info("No tailored CVs found yet. Run a search to generate some!")
    else:
        st.info("No tailored CVs directory found.")


# Header
st.title("CV Bot")
st.markdown("*Automated job search and application assistant*")

# Progress indicator
steps = ["Upload CV", "Select Job Titles", "Search Jobs", "View Results"]
cols = st.columns(4)
for i, (col, step_name) in enumerate(zip(cols, steps), 1):
    if i < st.session_state.step:
        col.success(f"✓ {step_name}")
    elif i == st.session_state.step:
        col.info(f"→ {step_name}")
    else:
        col.markdown(f"○ {step_name}")

st.divider()

# Step 1: Upload CV
if st.session_state.step == 1:
    st.header("Step 1: Upload Your CV")

    uploaded_file = st.file_uploader(
        "Choose your resume file",
        type=["pdf", "tex", "json"],
        help="Upload a PDF, LaTeX (.tex), or JSON resume file. PDFs will be automatically converted to LaTeX."
    )

    if uploaded_file:
        with st.spinner("Parsing resume..."):
            try:
                parsed, file_path, latex_content = parse_resume(
                    uploaded_file.read(),
                    uploaded_file.name
                )
                st.session_state.parsed_resume = parsed
                st.session_state.resume_path = file_path

                # Show parsed info
                st.success(f"Resume parsed for: **{parsed.get('name', 'Unknown')}**")

                # If PDF was converted to LaTeX, show download option
                if latex_content:
                    st.info("PDF converted to LaTeX successfully!")
                    with st.expander("View Generated LaTeX"):
                        st.code(latex_content[:2000] + "..." if len(latex_content) > 2000 else latex_content, language="latex")
                    st.download_button(
                        "Download Generated LaTeX",
                        latex_content,
                        file_name=uploaded_file.name.replace(".pdf", ".tex"),
                        mime="text/plain",
                    )

                col1, col2 = st.columns(2)
                with col1:
                    all_skills = []
                    skills_dict = parsed.get("skills", {})
                    for category, skills in skills_dict.items():
                        all_skills.extend(skills)
                    st.subheader(f"Skills ({len(all_skills)} found)")
                    # Show by category
                    for category, skills in skills_dict.items():
                        if skills:
                            st.write(f"**{category}:** {', '.join(skills)}")

                with col2:
                    experience = parsed.get("experience", [])
                    st.subheader(f"Experience ({len(experience)} positions)")
                    for exp in experience:
                        title = exp.get('title', 'Unknown')
                        org = exp.get('organization', '')
                        date_range = exp.get('date_range', '')
                        st.write(f"• **{title}**" + (f" at {org}" if org else "") + (f" ({date_range})" if date_range else ""))

                if st.button("Continue to Job Title Selection", type="primary"):
                    with st.spinner("Analyzing CV for job suggestions..."):
                        suggestions = get_job_suggestions(parsed)
                        st.session_state.suggested_titles = suggestions
                        st.session_state.step = 2
                        st.rerun()

            except Exception as e:
                st.error(f"Failed to parse resume: {e}")

# Step 2: Select Job Titles
elif st.session_state.step == 2:
    st.header("Step 2: Select Job Titles to Search")

    # Check LinkedIn session
    linkedin_ok = check_linkedin_session()
    indeed_ok = check_indeed_session()

    st.subheader("Platforms")
    platforms = st.multiselect(
        "Select platforms to search",
        options=["LinkedIn", "Indeed"],
        default=["LinkedIn"],
        help="LinkedIn is fastest; Indeed uses Playwright two-pane scraping.",
    )
    selected_platforms = [p.lower() for p in platforms]
    st.session_state.selected_platforms = selected_platforms

    colp1, colp2 = st.columns(2)
    with colp1:
        if linkedin_ok:
            st.success("LinkedIn: session profile present")
        else:
            st.warning("LinkedIn: not logged in")
        if st.button("Open LinkedIn Login"):
            import subprocess
            subprocess.Popen([sys.executable, str(Path(__file__).parent.parent / "simple_login.py"), "linkedin"])
            st.info("A browser window will open. Please login and close the window when done.")

    with colp2:
        if indeed_ok:
            st.success("Indeed: session profile present")
        else:
            st.warning("Indeed: not logged in")
        if st.button("Open Indeed Login"):
            _open_manual_browser_login_for_platform("indeed", "https://secure.indeed.com/account/login")
            st.info("A browser window will open. Please login and close the window when done.")

    linkedin_required = "linkedin" in selected_platforms
    indeed_required = "indeed" in selected_platforms
    linkedin_ready = (not linkedin_required) or linkedin_ok
    indeed_ready = (not indeed_required) or indeed_ok
    platforms_ready = linkedin_ready and indeed_ready
    st.session_state.linkedin_logged_in = linkedin_ok

    st.divider()

    # Show suggested titles
    st.subheader("Suggested Job Titles")
    st.markdown("*Based on your CV, here are recommended searches:*")

    selected = []
    for i, suggestion in enumerate(st.session_state.suggested_titles):
        col1, col2, col3 = st.columns([0.5, 3, 1])
        with col1:
            checked = st.checkbox("Select", key=f"title_{i}", value=i < 3, label_visibility="collapsed")
        with col2:
            st.write(f"**{suggestion.title}**")
            st.caption(f"{suggestion.reason} • Skills: {', '.join(suggestion.matching_skills[:3])}")
        with col3:
            st.metric("Match", f"{suggestion.relevance_score:.0%}")

        if checked:
            selected.append(suggestion.title)

    st.divider()

    # Custom title input
    custom_title = st.text_input("Add custom job title (optional)")
    if custom_title:
        selected.append(custom_title)

    # Location - free text input
    location = st.text_input(
        "Location",
        value="Remote",
        placeholder="e.g., Remote, New York, London, Germany",
        help="Enter any location or 'Remote' for remote jobs"
    )

    st.session_state.selected_titles = selected
    st.session_state.location = location

    col1, col2 = st.columns(2)
    with col1:
        if st.button("← Back"):
            st.session_state.step = 1
            st.rerun()
    with col2:
        search_disabled = (not selected) or (not platforms_ready) or (
            st.session_state.search_task is not None
            and st.session_state.search_task.get("status") in {"running", "queued", "cancelling"}
        )
        if st.button("Start Search →", type="primary", disabled=search_disabled):
            st.session_state.step = 3
            st.session_state.search_results = None
            start_background_search(
                st.session_state.resume_path,
                selected,
                st.session_state.location,
                st.session_state.get("selected_platforms", ["linkedin"]),
            )
            st.rerun()

# Step 3: Search in Progress
elif st.session_state.step == 3:
    st.header("Step 3: Searching for Jobs")

    st.info(f"Searching for: {', '.join(st.session_state.selected_titles)}")
    st.info(f"Location: {st.session_state.location}")

    task = st.session_state.get("search_task")

    if not task:
        st.warning("No active search found. Start a new search from the previous step.")
        if st.button("← Back to Title Selection"):
            st.session_state.step = 2
            st.rerun()
    else:
        progress_value = float(task.get("progress", 0.05))
        progress_value = max(0.0, min(1.0, progress_value))
        progress_text = task.get("message", "Preparing search...")
        status_label = task.get("status", "queued").capitalize()

        st.progress(progress_value)
        st.caption(f"{status_label}: {progress_text}")

        if task.get("status") in {"running", "queued", "cancelling"}:
            col1, col2 = st.columns([1, 1])
            with col1:
                if st.button("Cancel Search", type="secondary"):
                    cancel_current_search()
                    st.rerun()
            with col2:
                if st.button("← Back", type="secondary"):
                    st.session_state.step = 2
                    st.rerun()
        else:
            if st.button("← Back", type="secondary"):
                st.session_state.step = 2
                st.rerun()

        if st.session_state.search_error and task.get("status") in {"error", "cancelled"}:
            st.error(st.session_state.search_error)
            if st.button("Start Over", type="primary"):
                st.session_state.search_task = None
                st.session_state.search_error = None
                st.session_state.step = 2
                st.rerun()

        if task.get("log"):
            with st.expander("Live activity", expanded=False):
                from datetime import datetime

                for entry in reversed(task["log"][-15:]):
                    timestamp = datetime.fromtimestamp(entry["timestamp"]).strftime("%H:%M:%S")
                    stage = entry.get("stage") or "progress"
                    st.write(f"[{timestamp}] {stage}: {entry['message']} ({entry['progress']*100:.0f}%)")

        # Auto-refresh while running
        if task.get("status") in {"running", "queued", "cancelling"}:
            time.sleep(1.0)
            st.rerun()

# Step 4: Results
elif st.session_state.step == 4:
    st.header("Step 4: Search Results")

    result = st.session_state.search_results

    # Summary metrics
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Total Found", result.total_jobs_found)
    col2.metric("Eligible", len(result.eligible_jobs))
    col3.metric("Rejected", result.rejected_count)
    col4.metric("Duration", f"{result.search_duration_seconds:.1f}s")

    st.divider()

    # Filter options
    col1, col2 = st.columns(2)
    with col1:
        filter_easy_apply = st.checkbox("Easy Apply only", value=False)
    with col2:
        min_score = st.slider("Minimum match score", 0, 100, 50) / 100

    # Apply filters and count
    filtered_jobs = [
        job for job in result.eligible_jobs
        if (not filter_easy_apply or job.easy_apply) and job.match_score >= min_score
    ]

    # Job cards with filtered count
    total_eligible = len(result.eligible_jobs)
    filtered_count = len(filtered_jobs)
    if filtered_count < total_eligible:
        st.subheader(f"Matching Jobs (Showing {filtered_count} of {total_eligible})")
    else:
        st.subheader(f"Matching Jobs ({total_eligible})")

    for job in filtered_jobs:

        with st.expander(f"**{job.title}** at {job.company} - {job.match_score:.0%} match"):
            col1, col2 = st.columns([3, 1])

            with col1:
                st.write(f"**Location:** {job.location}")
                st.write(f"**Why it matches:** {job.match_reason}")
                st.write(f"**Found via:** {job.search_query}")

                platform = _platform_from_job(job.job_id, job.url)
                if platform == "indeed" and job.easy_apply:
                    st.success("Indeed Apply available")

                    st.caption("Resume for this application")
                    resume_upload = st.file_uploader(
                        "Upload a PDF resume to use for this application (optional)",
                        type=["pdf"],
                        key=f"indeed_resume_upload_{job.job_id}",
                        label_visibility="collapsed",
                    )
                    if resume_upload is not None:
                        saved_path = _save_uploaded_pdf(
                            resume_upload,
                            Path("data/uploads") / f"indeed_resume_{job.job_id}.pdf",
                        )
                        st.session_state[f"selected_resume_{job.job_id}"] = saved_path
                        st.success("Resume uploaded for this job")

                    if st.button(
                        "Open Indeed Apply (guided)",
                        key=f"indeed_apply_{job.job_id}",
                        type="primary",
                        use_container_width=True,
                    ):
                        from platforms.indeed_apply import open_indeed_apply

                        resume_pdf = st.session_state.get(f"selected_resume_{job.job_id}")
                        with st.spinner("Opening Indeed Apply in a browser..."):
                            apply_result = asyncio.run(
                                open_indeed_apply(
                                    job.url,
                                    applicant=_get_applicant_data_from_db_or_settings(),
                                    resume_pdf_path=resume_pdf,
                                    headless=False,
                                )
                            )
                        if apply_result.success:
                            if apply_result.flow == "company_site":
                                st.info("This job applies on the company site; opened in browser.")
                            else:
                                st.info("Continue the application in the opened browser (stops before submit).")
                            st.caption(f"URL: {apply_result.final_url}")
                        else:
                            st.error(f"Indeed apply failed: {apply_result.error}")

                elif platform == "linkedin" and job.easy_apply:
                    st.success("Easy Apply available")

                    st.caption("Resume for this application")
                    resume_upload = st.file_uploader(
                        "Upload a PDF resume to use for this application (optional)",
                        type=["pdf"],
                        key=f"resume_upload_{job.job_id}",
                        label_visibility="collapsed",
                    )
                    if resume_upload is not None:
                        saved_path = _save_uploaded_pdf(
                            resume_upload,
                            Path("data/uploads") / f"resume_{job.job_id}.pdf",
                        )
                        st.session_state[f"selected_resume_{job.job_id}"] = saved_path
                        st.success("Resume uploaded for this job")

                    # Check if already applied
                    already_applied = False
                    try:
                        from database.models import Application, ApplicationStatus
                        app_session = get_session()
                        existing_app = app_session.query(Application).filter(
                            Application.job_id == job.job_id,
                            Application.status == ApplicationStatus.SUBMITTED
                        ).first()
                        if existing_app:
                            already_applied = True
                            st.info(f"Already applied on {existing_app.applied_at.strftime('%Y-%m-%d')}")
                        app_session.close()
                    except:
                        pass

                    if not already_applied:
                        # Auto-use tailored CV - no user action needed
                        if job.tailored_cv_path:
                            tailored_pdf = Path(job.tailored_cv_path).with_suffix('.pdf')
                            if tailored_pdf.exists():
                                st.session_state[f"selected_resume_{job.job_id}"] = str(tailored_pdf)
                                st.caption(f"📄 Resume: Tailored CV for this job")

                        # Only show Preview button if questions not yet loaded
                        if not st.session_state.get(f"ea_result_{job.job_id}"):
                            if st.button("🎯 Apply with Tailored CV", key=f"preview_btn_{job.job_id}", type="primary", use_container_width=True):
                                st.session_state[f"fetching_ea_{job.job_id}"] = True

                        # Scrape questions if requested
                        if st.session_state.get(f"fetching_ea_{job.job_id}"):
                            with st.spinner("Opening browser and scraping Easy Apply form... (1-2 min)"):
                                try:
                                    import asyncio
                                    from platforms.linkedin_easy_apply import scrape_easy_apply_questions
                                    from pipeline.answer_generator import generate_all_answers

                                    # Get selected resume PDF path
                                    resume_pdf = st.session_state.get(f"selected_resume_{job.job_id}")
                                    # Fallback to tailored CV if no selection
                                    if not resume_pdf and job.tailored_cv_path:
                                        pdf_path = Path(job.tailored_cv_path).with_suffix('.pdf')
                                        if pdf_path.exists():
                                            resume_pdf = str(pdf_path)

                                    # Scrape questions
                                    scrape_result = asyncio.run(scrape_easy_apply_questions(
                                        job.url,
                                        resume_pdf_path=resume_pdf
                                    ))

                                    if scrape_result.success:
                                        # Convert FormField objects to dicts
                                        questions_data = [
                                            {
                                                'label': q.label,
                                                'field_type': q.field_type,
                                                'required': q.required,
                                                'options': q.options,
                                                'page': q.page_number,
                                            }
                                            for q in scrape_result.questions
                                        ]

                                        # Generate answers
                                        answered = generate_all_answers(
                                            questions=questions_data,
                                            resume_data=st.session_state.get("parsed_resume", {}),
                                            user_profile_id=st.session_state.get("user_profile_id"),
                                            job_location=job.location,
                                            job_title=job.title,
                                            company=job.company,
                                        )

                                        st.session_state[f"ea_result_{job.job_id}"] = {
                                            'success': True,
                                            'questions': answered,
                                            'pages': scrape_result.pages_traversed,
                                        }
                                    else:
                                        st.session_state[f"ea_result_{job.job_id}"] = {
                                            'success': False,
                                            'error': scrape_result.error,
                                        }

                                    st.session_state[f"fetching_ea_{job.job_id}"] = False
                                    st.rerun()

                                except Exception as e:
                                    st.error(f"Failed to scrape questions: {e}")
                                    st.session_state[f"fetching_ea_{job.job_id}"] = False

                        # Display results and review UI
                        ea_result = st.session_state.get(f"ea_result_{job.job_id}")
                        if ea_result:
                            st.divider()
                            if not ea_result.get("success"):
                                st.error(f"Failed to scrape: {ea_result.get('error', 'Unknown error')}")
                            else:
                                answered_questions = ea_result.get("questions") or []
                                if not answered_questions:
                                    st.warning("No questions found. The form might be pre-filled.")
                                else:
                                    st.subheader("📝 Review & Edit Answers")
                                    st.caption("Review the auto-generated answers below. Edit any that need correction, then click Apply.")

                                    st.info(f"Found {len(answered_questions)} questions across {ea_result.get('pages', '?')} pages")

                                    # Display Q&A with editable fields
                                    current_page = 0
                                    for i, aq in enumerate(answered_questions):
                                        # Page separator - handle both object and dict
                                        page_num = getattr(aq, 'page_number', None) or (aq.get('page_number', 1) if isinstance(aq, dict) else 1)
                                        if page_num != current_page:
                                            current_page = page_num
                                            st.markdown(f"**--- Page {current_page} ---**")

                                    # Get attributes safely (handle both object and dict)
                                    if isinstance(aq, dict):
                                        aq_label = aq.get('label', 'Unknown')
                                        aq_field_type = aq.get('field_type', 'text')
                                        aq_answer = aq.get('answer', '')
                                        aq_source = aq.get('source', 'unknown')
                                        aq_confidence = aq.get('confidence', 0.5)
                                        aq_options = aq.get('options', [])
                                        aq_required = aq.get('required', False)
                                    else:
                                        aq_label = getattr(aq, 'label', 'Unknown')
                                        aq_field_type = getattr(aq, 'field_type', 'text')
                                        aq_answer = getattr(aq, 'answer', '')
                                        aq_source = getattr(aq, 'source', 'unknown')
                                        aq_confidence = getattr(aq, 'confidence', 0.5)
                                        aq_options = getattr(aq, 'options', [])
                                        aq_required = getattr(aq, 'required', False)

                                    # Confidence badge
                                    if aq_confidence >= 0.8:
                                        conf_badge = "🟢 High"
                                    elif aq_confidence >= 0.5:
                                        conf_badge = "🟡 Medium"
                                    else:
                                        conf_badge = "🔴 Low"

                                    col_q, col_a = st.columns([2, 3])
                                    with col_q:
                                        req_badge = "*(required)*" if aq_required else ""
                                        st.markdown(f"**{aq_label}** {req_badge}")
                                        st.caption(f"Type: {aq_field_type} | Source: {aq_source}")
                                        if aq_options:
                                            st.caption(f"Options: {', '.join(aq_options[:5])}")

                                    with col_a:
                                        # Show appropriate input based on field type
                                        if aq_field_type in ['select', 'radio'] and aq_options:
                                            # Use radio buttons for radio type, selectbox for select
                                            if aq_field_type == 'radio':
                                                default_idx = aq_options.index(aq_answer) if aq_answer in aq_options else 0
                                                edited = st.radio(
                                                    f"Answer for {aq_label}",
                                                    aq_options,
                                                    index=default_idx,
                                                    key=f"edit_{job.job_id}_{i}",
                                                    label_visibility="collapsed",
                                                    horizontal=True
                                                )
                                            else:
                                                default_idx = aq_options.index(aq_answer) if aq_answer in aq_options else 0
                                                edited = st.selectbox(
                                                    f"Answer for {aq_label}",
                                                    aq_options,
                                                    index=default_idx,
                                                    key=f"edit_{job.job_id}_{i}",
                                                    label_visibility="collapsed"
                                                )
                                        elif aq_field_type == 'checkbox':
                                            edited = st.checkbox(
                                                aq_label,
                                                value=aq_answer.lower() in ['true', 'yes', '1', 'checked'],
                                                key=f"edit_{job.job_id}_{i}"
                                            )
                                            edited = "Yes" if edited else "No"
                                        elif aq_field_type == 'file':
                                            # File upload handled automatically with tailored CV
                                            resume_pdf = st.session_state.get(f"selected_resume_{job.job_id}", "")
                                            if resume_pdf:
                                                st.success(f"📄 {Path(resume_pdf).name}")
                                            # Don't set edited - file fields handled separately
                                        elif aq_field_type == 'textarea':
                                            edited = st.text_area(
                                                f"Answer for {aq_label}",
                                                value=aq_answer,
                                                key=f"edit_{job.job_id}_{i}",
                                                label_visibility="collapsed"
                                            )
                                        else:
                                            edited = st.text_input(
                                                f"Answer for {aq_label}",
                                                value=aq_answer,
                                                key=f"edit_{job.job_id}_{i}",
                                                label_visibility="collapsed"
                                            )
                                        st.caption(f"{conf_badge}")

                                    # Action buttons
                                    st.divider()
                                    col_submit, col_clear = st.columns(2)
                                    with col_submit:
                                        if st.button("🚀 Submit Application", key=f"submit_{job.job_id}", type="primary", use_container_width=True):
                                            st.session_state[f"submitting_{job.job_id}"] = True
                                            st.rerun()

                                    with col_clear:
                                        if st.button("🔄 Re-scan Form", key=f"clear_ea_{job.job_id}", use_container_width=True):
                                            if f"ea_result_{job.job_id}" in st.session_state:
                                                del st.session_state[f"ea_result_{job.job_id}"]
                                            st.session_state[f"fetching_ea_{job.job_id}"] = True
                                            st.rerun()

                    # Handle submission
                    if st.session_state.get(f"submitting_{job.job_id}"):
                        with st.spinner("Submitting application... Watch the browser!"):
                            try:
                                import asyncio
                                from platforms.linkedin_easy_apply import submit_easy_apply
                                from pipeline.answer_generator import AnswerGenerator

                                # Gather edited answers
                                ea_result = st.session_state.get(f"ea_result_{job.job_id}", {})
                                answered_questions = ea_result.get("questions", [])

                                answers_dict = {}
                                for i, aq in enumerate(answered_questions):
                                    # Get attributes safely
                                    if isinstance(aq, dict):
                                        aq_label = aq.get('label', '')
                                        aq_answer = aq.get('answer', '')
                                    else:
                                        aq_label = getattr(aq, 'label', '')
                                        aq_answer = getattr(aq, 'answer', '')

                                    edited_key = f"edit_{job.job_id}_{i}"
                                    if edited_key in st.session_state:
                                        answers_dict[aq_label] = st.session_state[edited_key]

                                        # Save to learned answers if user edited
                                        if st.session_state[edited_key] != aq_answer:
                                            try:
                                                generator = AnswerGenerator(
                                                    st.session_state.get("parsed_resume", {}),
                                                    st.session_state.get("user_profile_id")
                                                )
                                                generator.save_learned_answer(aq_label, st.session_state[edited_key])
                                            except:
                                                pass
                                    else:
                                        answers_dict[aq_label] = aq_answer

                                # Get selected resume PDF
                                resume_pdf = st.session_state.get(f"selected_resume_{job.job_id}")
                                # Fallback to tailored CV if no selection
                                if not resume_pdf and job.tailored_cv_path:
                                    pdf_path = Path(job.tailored_cv_path).with_suffix('.pdf')
                                    if pdf_path.exists():
                                        resume_pdf = str(pdf_path)

                                # Submit
                                submit_result = asyncio.run(submit_easy_apply(
                                    job.url,
                                    answers_dict,
                                    resume_pdf_path=resume_pdf
                                ))

                                if submit_result.success:
                                    st.success("Application submitted successfully!")

                                    # Save to database
                                    try:
                                        from database.models import Application, ApplicationStatus
                                        from datetime import datetime
                                        app_session = get_session()
                                        new_app = Application(
                                            job_id=job.job_id,
                                            status=ApplicationStatus.SUBMITTED,
                                            applied_at=datetime.utcnow(),
                                            resume_version=resume_pdf or job.tailored_cv_path,
                                        )
                                        app_session.add(new_app)
                                        app_session.commit()
                                        app_session.close()
                                    except Exception as e:
                                        st.warning(f"Could not save to database: {e}")

                                    # Clear state
                                    st.session_state[f"show_apply_{job.job_id}"] = False
                                    st.session_state[f"submitting_{job.job_id}"] = False
                                    if f"ea_result_{job.job_id}" in st.session_state:
                                        del st.session_state[f"ea_result_{job.job_id}"]
                                else:
                                    st.error(f"Submission failed: {submit_result.error}")
                                    st.session_state[f"submitting_{job.job_id}"] = False

                                st.rerun()

                            except Exception as e:
                                st.error(f"Submission error: {e}")
                                st.session_state[f"submitting_{job.job_id}"] = False

                if platform == "linkedin":
                    st.markdown(f"[View on LinkedIn]({job.url})")
                elif platform == "indeed":
                    st.markdown(f"[View on Indeed]({job.url})")
                else:
                    st.markdown(f"[View Job]({job.url})")

            with col2:
                st.metric("Match", f"{job.match_score:.0%}")

            # Cover letter
            if job.cover_letter:
                st.divider()
                st.subheader("Generated Cover Letter")
                st.text_area("", job.cover_letter, height=200, key=f"cl_{job.job_id}")
                st.download_button(
                    "Download Cover Letter",
                    job.cover_letter,
                    file_name=f"cover_letter_{job.company}_{job.title[:20]}.txt",
                    key=f"dl_cl_{job.job_id}"
                )

            # Tailored CV
            if job.tailored_cv_path:
                st.divider()
                st.subheader("Tailored CV")
                try:
                    with open(job.tailored_cv_path, "r") as f:
                        cv_content = f.read()

                    col_dl1, col_dl2 = st.columns(2)
                    with col_dl1:
                        st.download_button(
                            "Download LaTeX (.tex)",
                            cv_content,
                            file_name=Path(job.tailored_cv_path).name,
                            key=f"dl_cv_tex_{job.job_id}"
                        )
                    with col_dl2:
                        # Generate PDF on-demand
                        pdf_path = Path(job.tailored_cv_path).with_suffix('.pdf')
                        if pdf_path.exists():
                            with open(pdf_path, "rb") as f:
                                pdf_content = f.read()
                            st.download_button(
                                "Download PDF",
                                pdf_content,
                                file_name=pdf_path.name,
                                mime="application/pdf",
                                key=f"dl_cv_pdf_{job.job_id}"
                            )
                        else:
                            if st.button("Generate PDF", key=f"gen_pdf_{job.job_id}"):
                                from resume.latex_generator import compile_latex_to_pdf
                                with st.spinner("Compiling PDF..."):
                                    result = compile_latex_to_pdf(job.tailored_cv_path)
                                    if result:
                                        st.success("PDF generated!")
                                        st.rerun()
                                    else:
                                        st.error("PDF compilation failed")
                except Exception as e:
                    st.caption(f"Tailored CV: {job.tailored_cv_path}")

    st.divider()

    # Actions
    col1, col2 = st.columns(2)
    with col1:
        if st.button("← Search Again"):
            st.session_state.step = 2
            st.rerun()
    with col2:
        if st.button("Start New"):
            for key in list(st.session_state.keys()):
                del st.session_state[key]
            st.rerun()


# Sidebar
with st.sidebar:
    st.header("CV Bot")
    st.markdown("---")

    # API Key Configuration
    st.subheader("API Configuration")

    api_key = st.text_input(
        "OpenRouter API Key",
        value=st.session_state.api_key,
        type="password",
        placeholder="sk-or-...",
        help="Get your API key from openrouter.ai"
    )
    st.session_state.api_key = api_key

    # Set environment variable when key is provided
    if api_key:
        import os
        os.environ["OPENROUTER_API_KEY"] = api_key
        st.success("OpenRouter API key set")
    else:
        st.warning("API key required for AI features")

    st.markdown("---")

    # Profile Section
    st.subheader("My Profile")

    # Initialize database for profile
    try:
        init_db(settings.database_url)
        profile_session = get_session()

        # Get or create user profile
        profile = profile_session.query(UserProfile).first()
        if not profile:
            profile = UserProfile(name="", email="", phone="")
            profile_session.add(profile)
            profile_session.commit()
            profile_session.refresh(profile)

        st.session_state.user_profile_id = profile.id

        with st.expander("Edit Profile", expanded=False):
            # Basic info
            new_name = st.text_input("Name", value=profile.name or "", key="profile_name")
            new_email = st.text_input("Email", value=profile.email or "", key="profile_email")
            new_phone = st.text_input("Phone", value=profile.phone or "", key="profile_phone")

            # Work Authorizations
            st.markdown("**Work Authorization**")
            st.caption("Select countries and set your authorization status")

            # Get existing authorizations
            existing_auths = {wa.country: wa for wa in profile.work_authorizations}

            # Full list of countries (sorted, with common ones first)
            all_countries = [
                # Common job market countries first
                "USA", "UK", "Canada", "Germany", "Australia", "Netherlands",
                "France", "Ireland", "Singapore", "Switzerland", "Sweden",
                "Remote",  # Special option for remote-only
                # Rest alphabetically
                "Argentina", "Austria", "Belgium", "Brazil", "Chile", "China",
                "Colombia", "Czech Republic", "Denmark", "Egypt", "Finland",
                "Greece", "Hong Kong", "Hungary", "India", "Indonesia", "Israel",
                "Italy", "Japan", "Jordan", "Luxembourg", "Malaysia", "Mexico", "New Zealand",
                "Norway", "Pakistan", "Philippines", "Poland", "Portugal", "Qatar",
                "Romania", "Russia", "Saudi Arabia", "South Africa", "South Korea",
                "Spain", "Taiwan", "Thailand", "Turkey", "UAE", "Ukraine", "Vietnam"
            ]

            auth_statuses = ["Citizen", "Permanent Resident", "Work Visa", "Need Sponsorship", "Not Authorized"]

            # Get currently selected countries (existing + any newly selected)
            existing_countries = list(existing_auths.keys())

            # Multiselect for countries
            selected_countries = st.multiselect(
                "Select countries",
                options=all_countries,
                default=existing_countries,
                key="auth_countries_select",
                help="Choose countries where you want to set work authorization"
            )

            # Show status for each selected country
            auth_updates = {}
            if selected_countries:
                for country in selected_countries:
                    current_status = existing_auths.get(country)
                    current_value = current_status.status if current_status else auth_statuses[0]
                    if current_value not in auth_statuses:
                        current_value = auth_statuses[0]

                    col1, col2 = st.columns([1, 2])
                    with col1:
                        st.markdown(f"**{country}**")
                    with col2:
                        new_status = st.selectbox(
                            f"Status for {country}",
                            auth_statuses,
                            index=auth_statuses.index(current_value),
                            key=f"auth_{country}",
                            label_visibility="collapsed"
                        )
                    auth_updates[country] = new_status
            else:
                st.info("Select countries above to set work authorization")

            # Save button
            if st.button("Save Profile", type="primary", use_container_width=True):
                try:
                    # Update profile
                    profile.name = new_name
                    profile.email = new_email
                    profile.phone = new_phone

                    # Update authorizations for selected countries
                    for country, status in auth_updates.items():
                        existing = existing_auths.get(country)
                        if existing:
                            existing.status = status
                        else:
                            new_auth = WorkAuthorization(
                                user_id=profile.id,
                                country=country,
                                status=status
                            )
                            profile_session.add(new_auth)

                    # Remove authorizations for countries no longer selected
                    for country, auth in existing_auths.items():
                        if country not in auth_updates:
                            profile_session.delete(auth)

                    profile_session.commit()
                    st.success("Profile saved!")
                    st.rerun()
                except Exception as e:
                    profile_session.rollback()
                    st.error(f"Error saving profile: {e}")

        # Show profile summary
        if profile.name:
            st.caption(f"👤 {profile.name}")
        if profile.phone:
            st.caption(f"📞 {profile.phone}")

        # Show work authorizations summary
        if profile.work_authorizations:
            auth_summary = []
            for wa in profile.work_authorizations:
                icon = {"Citizen": "🟢", "Permanent Resident": "🟢", "Work Visa": "🟡",
                        "Need Sponsorship": "🟠", "Not Authorized": "🔴"}.get(wa.status, "⚪")
                auth_summary.append(f"{icon} {wa.country}")
            st.caption(f"Work auth: {', '.join(auth_summary)}")

        profile_session.close()
    except Exception as e:
        st.warning(f"Profile unavailable: {e}")

    st.markdown("---")

    st.subheader("How it works")
    st.markdown("""
    1. **Upload** your resume (LaTeX/JSON)
    2. **Select** job titles to search
    3. **Review** matching jobs
    4. **Download** cover letters & tailored CVs
    """)

    st.markdown("---")

    st.subheader("Status")
    if check_linkedin_session():
        st.success("LinkedIn: Connected")
    else:
        st.warning("LinkedIn: Not connected")

    if check_indeed_session():
        st.success("Indeed: Connected")
    else:
        st.warning("Indeed: Not connected")

    if st.session_state.parsed_resume:
        st.info(f"CV: {st.session_state.parsed_resume.get('name', 'Loaded')}")

    st.markdown("---")

    st.subheader("Logins")
    col_login_1, col_login_2 = st.columns(2)
    with col_login_1:
        if st.button("Login LinkedIn", use_container_width=True):
            import subprocess
            subprocess.Popen([sys.executable, str(Path(__file__).parent.parent / "simple_login.py"), "linkedin"])
            st.info("Browser opened for LinkedIn login.")
    with col_login_2:
        if st.button("Login Indeed", use_container_width=True):
            _open_manual_browser_login_for_platform("indeed", "https://secure.indeed.com/account/login")
            st.info("Browser opened for Indeed login (manual browser).")

    st.markdown("---")

    # History button
    if st.button("View History", use_container_width=True):
        st.session_state.show_history = True
        st.rerun()

    if st.button("Reset All", use_container_width=True):
        for key in list(st.session_state.keys()):
            del st.session_state[key]
        st.rerun()


# History View
if st.session_state.show_history:
    st.header("Search Run History")

    if st.button("← Back to Main"):
        st.session_state.show_history = False
        st.rerun()

    st.divider()

    # Initialize database
    try:
        init_db(settings.database_url)
        session = get_session()
    except Exception as e:
        st.error(f"Failed to connect to database: {e}")
        st.info("Showing file-based history as fallback...")
        # Fall back to file-based view
        show_file_based_history()
        st.stop()

    # Query all runs, newest first
    runs = session.query(Run).order_by(Run.created_at.desc()).all()

    if not runs:
        st.info("No search runs found in database. Run a search first!")
        # Show file-based history as fallback
        show_file_based_history()
    else:
        st.success(f"Found {len(runs)} search runs")

        for run in runs:
            with st.expander(f"Run #{run.id}: {run.resume_name} - {run.created_at.strftime('%Y-%m-%d %H:%M')}", expanded=False):
                # Restore full state (chat-like) if snapshot exists
                snapshot_row = session.query(RunSnapshot).filter(RunSnapshot.run_id == run.id).first()
                if snapshot_row:
                    if st.button(f"Open Run #{run.id}", key=f"open_run_{run.id}", type="primary"):
                        import json as _json

                        snapshot = _json.loads(snapshot_row.snapshot_json)
                        st.session_state.parsed_resume = snapshot.get("parsed_resume")
                        st.session_state.resume_path = snapshot.get("resume_path")
                        st.session_state.selected_titles = snapshot.get("selected_titles", [])
                        st.session_state.location = snapshot.get("location", "Remote")
                        st.session_state.search_results = _result_from_snapshot(snapshot)
                        st.session_state.show_history = False
                        st.session_state.step = 4
                        st.rerun()

                col1, col2, col3, col4 = st.columns(4)
                with col1:
                    st.metric("Total Jobs", run.total_jobs_found)
                with col2:
                    st.metric("Eligible", run.eligible_jobs_count)
                with col3:
                    st.metric("Rejected", run.rejected_count)
                with col4:
                    st.metric("Duration", f"{run.search_duration_seconds:.1f}s")

                # Run details
                st.markdown(f"**Resume:** {run.resume_name}")
                st.markdown(f"**Location:** {run.location}")
                st.markdown(f"**Status:** {run.status}")
                st.markdown(f"**Run ID:** {run.id}")

                # Search queries
                try:
                    import json
                    queries = json.loads(run.search_queries) if run.search_queries else []
                    if queries:
                        st.markdown("**Search Queries:**")
                        for q in queries:
                            st.markdown(f"- {q}")
                except:
                    pass

                st.divider()

                # Tailored CVs for this run
                tailored_cvs = session.query(TailoredCV).filter(TailoredCV.run_id == run.id).all()
                if tailored_cvs:
                    st.subheader(f"Tailored CVs ({len(tailored_cvs)})")
                    for cv in tailored_cvs:
                        col1, col2 = st.columns(2)
                        with col1:
                            if cv.latex_content:
                                st.download_button(
                                    "Download LaTeX",
                                    cv.latex_content,
                                    file_name=Path(cv.file_path).name,
                                    key=f"run_{run.id}_cv_{cv.id}_tex"
                                )
                        with col2:
                            if cv.pdf_path and Path(cv.pdf_path).exists():
                                with open(cv.pdf_path, "rb") as f:
                                    pdf_content = f.read()
                                st.download_button(
                                    "Download PDF",
                                    pdf_content,
                                    file_name=Path(cv.pdf_path).name,
                                    mime="application/pdf",
                                    key=f"run_{run.id}_cv_{cv.id}_pdf"
                                )
                            else:
                                if st.button("Generate PDF", key=f"gen_pdf_{cv.id}"):
                                    from resume.latex_generator import compile_latex_to_pdf
                                    with st.spinner("Compiling..."):
                                        result = compile_latex_to_pdf(cv.file_path)
                                        if result:
                                            cv.pdf_path = result
                                            session.commit()
                                            st.success("Done!")
                                            st.rerun()
                                        else:
                                            st.error("Failed")
                        st.caption(f"File: {cv.file_path}")
                        if cv.job:
                            st.caption(f"Job: {cv.job.title} at {cv.job.company}")
                else:
                    st.info("No tailored CVs saved for this run.")

                # Jobs - displayed like main results
                jobs = session.query(Job).join(Run.jobs).filter(Run.id == run.id).all()
                if jobs:
                    st.subheader(f"Jobs ({len(jobs)})")

                    # Filter for eligible only
                    eligible_jobs = [j for j in jobs if j.bouncer_eligible]

                    for job in eligible_jobs:
                        # Find tailored CV for this job
                        job_cv = session.query(TailoredCV).filter(
                            TailoredCV.run_id == run.id,
                            TailoredCV.job_id == job.id
                        ).first()

                        match_score = job.bouncer_confidence or 0.5

                        with st.expander(f"**{job.title}** at {job.company} - {match_score:.0%} match"):
                            col1, col2 = st.columns([3, 1])

                            with col1:
                                st.write(f"**Location:** {job.location}")
                                if job.bouncer_reason:
                                    st.write(f"**Why it matches:** {job.bouncer_reason}")

                                if job.is_easy_apply and job.platform == "linkedin":
                                    st.success("Easy Apply available")

                                    # Check if already applied
                                    from database.models import Application, ApplicationStatus
                                    existing_app = session.query(Application).filter(
                                        Application.job_id == job.id,
                                        Application.status == ApplicationStatus.SUBMITTED
                                    ).first()

                                    if existing_app:
                                        st.info(f"Already applied on {existing_app.applied_at.strftime('%Y-%m-%d')}")
                                    else:
                                        # Auto-use tailored CV - same as main view
                                        resume_pdf = None
                                        if job_cv and job_cv.pdf_path and Path(job_cv.pdf_path).exists():
                                            resume_pdf = job_cv.pdf_path
                                            st.session_state[f"hist_selected_resume_{run.id}_{job.id}"] = resume_pdf
                                            st.caption(f"📄 Resume: Tailored CV for this job")

                                        resume_upload = st.file_uploader(
                                            "Upload a PDF resume to use for this application (optional)",
                                            type=["pdf"],
                                            key=f"hist_resume_upload_{run.id}_{job.id}",
                                        )
                                        if resume_upload is not None:
                                            saved_path = _save_uploaded_pdf(
                                                resume_upload,
                                                Path("data/uploads") / f"resume_hist_{run.id}_{job.id}.pdf",
                                            )
                                            st.session_state[f"hist_selected_resume_{run.id}_{job.id}"] = saved_path
                                            resume_pdf = saved_path
                                            st.success("Resume uploaded for this job")

                                        # Apply button - same label as main view
                                        if not st.session_state.get(f"hist_ea_result_{run.id}_{job.id}"):
                                            if st.button("🎯 Apply with Tailored CV", key=f"hist_preview_{run.id}_{job.id}", type="primary", use_container_width=True):
                                                st.session_state[f"hist_fetching_{run.id}_{job.id}"] = True

                                        # Fetch questions
                                        if st.session_state.get(f"hist_fetching_{run.id}_{job.id}"):
                                            with st.spinner("Scraping Easy Apply form... (1-2 min)"):
                                                try:
                                                    import asyncio
                                                    from platforms.linkedin_easy_apply import scrape_easy_apply_questions
                                                    from pipeline.answer_generator import generate_all_answers

                                                    scrape_result = asyncio.run(scrape_easy_apply_questions(
                                                        job.url,
                                                        resume_pdf_path=resume_pdf
                                                    ))

                                                    if scrape_result.success:
                                                        questions_data = [
                                                            {'label': q.label, 'field_type': q.field_type, 'required': q.required, 'options': q.options, 'page': q.page_number}
                                                            for q in scrape_result.questions
                                                        ]

                                                        answered = generate_all_answers(
                                                            questions=questions_data,
                                                            resume_data=st.session_state.get("parsed_resume", {}),
                                                            user_profile_id=st.session_state.get("user_profile_id"),
                                                            job_location=job.location,
                                                            job_title=job.title,
                                                            company=job.company,
                                                        )

                                                        st.session_state[f"hist_ea_result_{run.id}_{job.id}"] = {
                                                            'success': True,
                                                            'questions': answered,
                                                            'pages': scrape_result.pages_traversed,
                                                        }
                                                    else:
                                                        st.session_state[f"hist_ea_result_{run.id}_{job.id}"] = {
                                                            'success': False,
                                                            'error': scrape_result.error,
                                                        }

                                                    st.session_state[f"hist_fetching_{run.id}_{job.id}"] = False
                                                    st.rerun()
                                                except Exception as e:
                                                    st.error(f"Failed: {e}")
                                                    st.session_state[f"hist_fetching_{run.id}_{job.id}"] = False

                                # Show Easy Apply results & handle submission
                                if st.session_state.get(f"hist_ea_result_{run.id}_{job.id}"):
                                            ea_result = st.session_state[f"hist_ea_result_{run.id}_{job.id}"]
                                            st.divider()

                                            if ea_result.get("success"):
                                                answered_questions = ea_result.get("questions", [])

                                                # Handle submission
                                                if st.session_state.get(f"hist_submitting_{run.id}_{job.id}"):
                                                    with st.spinner("Submitting application..."):
                                                        try:
                                                            from platforms.linkedin_easy_apply import submit_easy_apply
                                                            from pipeline.answer_generator import AnswerGenerator

                                                            # Collect edited answers
                                                            answers_dict = {}
                                                            for i, aq in enumerate(answered_questions):
                                                                if isinstance(aq, dict):
                                                                    aq_label = aq.get('label', '')
                                                                    aq_answer = aq.get('answer', '')
                                                                    aq_field_type = aq.get('field_type', 'text')
                                                                else:
                                                                    aq_label = getattr(aq, 'label', '')
                                                                    aq_answer = getattr(aq, 'answer', '')
                                                                    aq_field_type = getattr(aq, 'field_type', 'text')

                                                                if aq_field_type != 'file':
                                                                    edited_key = f"hist_edit_{run.id}_{job.id}_{i}"
                                                                    if edited_key in st.session_state:
                                                                        answers_dict[aq_label] = st.session_state[edited_key]
                                                                    else:
                                                                        answers_dict[aq_label] = aq_answer

                                                            submit_result = asyncio.run(submit_easy_apply(
                                                                job.url,
                                                                answers_dict,
                                                                resume_pdf_path=resume_pdf
                                                            ))

                                                            if submit_result.success:
                                                                st.success("Application submitted!")
                                                                try:
                                                                    from datetime import datetime
                                                                    new_app = Application(
                                                                        job_id=job.id,
                                                                        status=ApplicationStatus.SUBMITTED,
                                                                        applied_at=datetime.utcnow(),
                                                                        resume_version=resume_pdf,
                                                                    )
                                                                    session.add(new_app)
                                                                    session.commit()
                                                                except:
                                                                    pass
                                                                del st.session_state[f"hist_ea_result_{run.id}_{job.id}"]
                                                                st.session_state[f"hist_submitting_{run.id}_{job.id}"] = False
                                                                st.rerun()
                                                            else:
                                                                st.error(f"Submission failed: {submit_result.error}")
                                                                st.session_state[f"hist_submitting_{run.id}_{job.id}"] = False
                                                        except Exception as e:
                                                            st.error(f"Error: {e}")
                                                            st.session_state[f"hist_submitting_{run.id}_{job.id}"] = False

                                                elif answered_questions:
                                                    st.subheader("📝 Review & Edit Answers")
                                                    st.info(f"Found {len(answered_questions)} questions across {ea_result.get('pages', '?')} pages")

                                                    current_page = 0
                                                    for i, aq in enumerate(answered_questions):
                                                        page_num = getattr(aq, 'page_number', 1) if not isinstance(aq, dict) else aq.get('page_number', 1)
                                                        if page_num != current_page:
                                                            current_page = page_num
                                                            st.markdown(f"**--- Page {current_page} ---**")

                                                        if isinstance(aq, dict):
                                                            aq_label, aq_field_type, aq_answer = aq.get('label', ''), aq.get('field_type', 'text'), aq.get('answer', '')
                                                            aq_options, aq_confidence, aq_required = aq.get('options', []), aq.get('confidence', 0.5), aq.get('required', False)
                                                        else:
                                                            aq_label, aq_field_type, aq_answer = getattr(aq, 'label', ''), getattr(aq, 'field_type', 'text'), getattr(aq, 'answer', '')
                                                            aq_options, aq_confidence, aq_required = getattr(aq, 'options', []), getattr(aq, 'confidence', 0.5), getattr(aq, 'required', False)

                                                        conf_badge = "🟢 High" if aq_confidence >= 0.8 else ("🟡 Medium" if aq_confidence >= 0.5 else "🔴 Low")

                                                        col_q, col_a = st.columns([2, 3])
                                                        with col_q:
                                                            req_mark = " *" if aq_required else ""
                                                            st.markdown(f"**{aq_label}**{req_mark}")
                                                        with col_a:
                                                            if aq_field_type in ['select', 'radio'] and aq_options:
                                                                default_idx = aq_options.index(aq_answer) if aq_answer in aq_options else 0
                                                                if aq_field_type == 'radio':
                                                                    st.radio("Select", aq_options, index=default_idx, key=f"hist_edit_{run.id}_{job.id}_{i}", horizontal=True, label_visibility="collapsed")
                                                                else:
                                                                    st.selectbox("Select", aq_options, index=default_idx, key=f"hist_edit_{run.id}_{job.id}_{i}", label_visibility="collapsed")
                                                            elif aq_field_type == 'checkbox':
                                                                checked = aq_answer.lower() in ['true', 'yes', '1']
                                                                st.checkbox("Yes", value=checked, key=f"hist_edit_{run.id}_{job.id}_{i}")
                                                            elif aq_field_type == 'file':
                                                                if resume_pdf:
                                                                    st.success(f"📄 {Path(resume_pdf).name}")
                                                            elif aq_field_type == 'textarea':
                                                                st.text_area("Answer", value=aq_answer, key=f"hist_edit_{run.id}_{job.id}_{i}", label_visibility="collapsed")
                                                            else:
                                                                st.text_input("Answer", value=aq_answer, key=f"hist_edit_{run.id}_{job.id}_{i}", label_visibility="collapsed")
                                                            st.caption(conf_badge)

                                                    # Action buttons
                                                    st.divider()
                                                    col_sub, col_clr = st.columns(2)
                                                    with col_sub:
                                                        if st.button("🚀 Submit Application", key=f"hist_submit_{run.id}_{job.id}", type="primary", use_container_width=True):
                                                            st.session_state[f"hist_submitting_{run.id}_{job.id}"] = True
                                                            st.rerun()
                                                    with col_clr:
                                                        if st.button("🔄 Re-scan Form", key=f"hist_rescan_{run.id}_{job.id}", use_container_width=True):
                                                            del st.session_state[f"hist_ea_result_{run.id}_{job.id}"]
                                                            st.session_state[f"hist_fetching_{run.id}_{job.id}"] = True
                                                            st.rerun()
                                            else:
                                                st.error(f"Failed: {ea_result.get('error', 'Unknown')}")

                                st.markdown(f"[View on LinkedIn]({job.url})")

                                if job.is_easy_apply and job.platform == "indeed":
                                    st.success("Indeed Apply available")

                                    resume_upload = st.file_uploader(
                                        "Upload a PDF resume to use for this application (optional)",
                                        type=["pdf"],
                                        key=f"hist_indeed_resume_upload_{run.id}_{job.id}",
                                    )
                                    resume_pdf = None
                                    if resume_upload is not None:
                                        resume_pdf = _save_uploaded_pdf(
                                            resume_upload,
                                            Path("data/uploads") / f"resume_hist_{run.id}_{job.id}_indeed.pdf",
                                        )
                                        st.success("Resume uploaded for this job")

                                    if st.button("Open Indeed Apply (guided)", key=f"hist_indeed_apply_{run.id}_{job.id}", type="primary", use_container_width=True):
                                        from platforms.indeed_apply import open_indeed_apply

                                        with st.spinner("Opening Indeed Apply in a browser..."):
                                            apply_result = asyncio.run(
                                                open_indeed_apply(
                                                    job.url,
                                                    applicant=_get_applicant_data_from_db_or_settings(),
                                                    resume_pdf_path=resume_pdf,
                                                    headless=False,
                                                )
                                            )
                                        if apply_result.success:
                                            st.info("Continue the application in the opened browser (stops before submit).")
                                            st.caption(f"URL: {apply_result.final_url}")
                                        else:
                                            st.error(f"Indeed apply failed: {apply_result.error}")

                            with col2:
                                st.metric("Match", f"{match_score:.0%}")

                            # Tailored CV download
                            if job_cv:
                                st.divider()
                                st.subheader("Tailored CV")
                                col_tex, col_pdf = st.columns(2)
                                with col_tex:
                                    if job_cv.latex_content:
                                        st.download_button("Download LaTeX", job_cv.latex_content, file_name=Path(job_cv.file_path).name, key=f"hist_dl_tex_{run.id}_{job.id}")
                                with col_pdf:
                                    if job_cv.pdf_path and Path(job_cv.pdf_path).exists():
                                        with open(job_cv.pdf_path, "rb") as f:
                                            st.download_button("Download PDF", f.read(), file_name=Path(job_cv.pdf_path).name, mime="application/pdf", key=f"hist_dl_pdf_{run.id}_{job.id}")

    session.close()
    st.stop()  # Don't show the rest of the UI when viewing history
