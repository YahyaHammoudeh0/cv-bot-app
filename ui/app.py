"""Simple Streamlit UI for CV Bot."""

import streamlit as st
import asyncio
import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

# Database imports
from database.models import init_db, get_session, Run, Job, TailoredCV, UserProfile, WorkAuthorization, LearnedAnswer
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


def check_linkedin_session():
    """Check if LinkedIn session exists."""
    profile_dir = Path("data/browser_profile/Default")
    cookies_file = profile_dir / "Cookies"
    return cookies_file.exists()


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


def get_job_suggestions(parsed_resume: dict) -> list:
    """Get job title suggestions from resume."""
    from pipeline.job_suggester import JobSuggester
    from core.llm_client import create_llm_client

    llm = create_llm_client()
    suggester = JobSuggester(llm)
    return suggester.suggest_from_resume(parsed_resume, max_suggestions=8)


async def run_search(resume_path: str, titles: list, location: str):
    """Run the search pipeline."""
    from pipeline.dynamic_search import DynamicSearchPipeline

    pipeline = DynamicSearchPipeline(
        max_pages_per_query=3,  # 3 pages = ~75 jobs per search query (conservative to avoid rate limit)
        generate_cover_letters=True,
        tailor_cvs=True,
    )

    return await pipeline.run(
        resume_path=resume_path,
        location=location,
        custom_titles=titles,
        max_titles=len(titles),
    )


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

    if not linkedin_ok:
        st.warning("LinkedIn session not found. Please login first.")
        if st.button("Open LinkedIn Login"):
            import subprocess
            subprocess.Popen([
                sys.executable,
                str(Path(__file__).parent.parent / "simple_login.py"),
                "linkedin"
            ])
            st.info("A browser window will open. Please login to LinkedIn and close the window when done.")

        if st.button("Check Login Status"):
            if check_linkedin_session():
                st.session_state.linkedin_logged_in = True
                st.success("LinkedIn session found!")
                st.rerun()
    else:
        st.success("LinkedIn session active")
        st.session_state.linkedin_logged_in = True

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
        if st.button("Start Search →", type="primary", disabled=not selected or not linkedin_ok):
            st.session_state.step = 3
            st.rerun()

# Step 3: Search in Progress
elif st.session_state.step == 3:
    st.header("Step 3: Searching for Jobs")

    st.info(f"Searching for: {', '.join(st.session_state.selected_titles)}")
    st.info(f"Location: {st.session_state.location}")

    progress_bar = st.progress(0)
    status_text = st.empty()

    # Run the search
    status_text.text("Starting search...")
    progress_bar.progress(10)

    try:
        result = asyncio.run(run_search(
            st.session_state.resume_path,
            st.session_state.selected_titles,
            st.session_state.location,
        ))

        progress_bar.progress(90)
        status_text.text("Generating tailored CVs and PDFs...")

        import time
        time.sleep(1)  # Brief pause for visual feedback

        progress_bar.progress(100)
        status_text.text(f"Done! Found {result.total_jobs_found} jobs, {len(result.eligible_jobs)} eligible")

        time.sleep(1.5)  # Let user see the results summary

        st.session_state.search_results = result
        st.session_state.step = 4
        st.rerun()

    except Exception as e:
        st.error(f"Search failed: {e}")
        if st.button("Try Again"):
            st.rerun()
        if st.button("← Back to Title Selection"):
            st.session_state.step = 2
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

    # Job cards
    st.subheader(f"Matching Jobs ({len(result.eligible_jobs)})")

    for job in result.eligible_jobs:
        # Apply filters
        if filter_easy_apply and not job.easy_apply:
            continue
        if job.match_score < min_score:
            continue

        with st.expander(f"**{job.title}** at {job.company} - {job.match_score:.0%} match"):
            col1, col2 = st.columns([3, 1])

            with col1:
                st.write(f"**Location:** {job.location}")
                st.write(f"**Why it matches:** {job.match_reason}")
                st.write(f"**Found via:** {job.search_query}")

                if job.easy_apply:
                    st.success("Easy Apply available")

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
                        # Only show Preview button if questions not yet loaded
                        if not st.session_state.get(f"ea_result_{job.job_id}"):
                            if st.button("🎯 Preview Questions & Prepare Application", key=f"preview_btn_{job.job_id}", type="primary", use_container_width=True):
                                st.session_state[f"fetching_ea_{job.job_id}"] = True

                    # Scrape questions if requested
                    if st.session_state.get(f"fetching_ea_{job.job_id}"):
                        with st.spinner("Opening browser and scraping Easy Apply form... (1-2 min)"):
                            try:
                                import asyncio
                                from platforms.linkedin_easy_apply import scrape_easy_apply_questions
                                from pipeline.answer_generator import generate_all_answers

                                # Get resume PDF path if available
                                resume_pdf = None
                                if job.tailored_cv_path:
                                    from pathlib import Path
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
                    if st.session_state.get(f"ea_result_{job.job_id}"):
                        ea_result = st.session_state[f"ea_result_{job.job_id}"]
                        st.divider()

                        if ea_result.get("success"):
                            answered_questions = ea_result.get("questions", [])

                            if answered_questions:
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
                                        # Always show editable field
                                        if aq_field_type == 'select' and aq_options:
                                            default_idx = aq_options.index(aq_answer) if aq_answer in aq_options else 0
                                            edited = st.selectbox(
                                                f"Answer for {aq_label}",
                                                aq_options,
                                                index=default_idx,
                                                key=f"edit_{job.job_id}_{i}",
                                                label_visibility="collapsed"
                                            )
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
                                    if st.button("🔄 Re-scan Questions", key=f"clear_ea_{job.job_id}", use_container_width=True):
                                        if f"ea_result_{job.job_id}" in st.session_state:
                                            del st.session_state[f"ea_result_{job.job_id}"]
                                        st.session_state[f"fetching_ea_{job.job_id}"] = True
                                        st.rerun()
                            else:
                                st.warning("No questions found. The form might be pre-filled.")
                        else:
                            st.error(f"Failed to scrape: {ea_result.get('error', 'Unknown error')}")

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

                                # Get resume PDF
                                resume_pdf = None
                                if job.tailored_cv_path:
                                    from pathlib import Path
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
                                            resume_version=job.tailored_cv_path,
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

                st.markdown(f"[View on LinkedIn]({job.url})")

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
                "Italy", "Japan", "Luxembourg", "Malaysia", "Mexico", "New Zealand",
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

    if st.session_state.parsed_resume:
        st.info(f"CV: {st.session_state.parsed_resume.get('name', 'Loaded')}")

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

                # Jobs with model justifications
                jobs = session.query(Job).join(Run.jobs).filter(Run.id == run.id).all()
                if jobs:
                    with st.expander(f"Jobs ({len(jobs)}) with Model Justifications"):
                        for job in jobs:
                            st.markdown(f"##### {job.title} at {job.company}")
                            col1, col2 = st.columns(2)
                            with col1:
                                st.markdown(f"**Location:** {job.location}")
                                st.markdown(f"**Eligible:** {'✅' if job.bouncer_eligible else '❌'}")
                                if job.bouncer_confidence:
                                    st.markdown(f"**Confidence:** {job.bouncer_confidence:.0%}")
                            with col2:
                                st.markdown(f"**URL:** [Link]({job.url})")
                                if job.is_easy_apply:
                                    st.markdown("**Easy Apply:** ✅")
                                    
                                    # Easy Apply Question Helper button for history jobs
                                    ea_btn_key = f"hist_ea_{run.id}_{job.id}"
                                    result_key = f"hist_ea_result_{run.id}_{job.id}"
                                    
                                    if result_key not in st.session_state:
                                        if st.button("🎯 Get Answers", key=ea_btn_key):
                                            # Execute inline - no rerun
                                            with st.spinner("Scraping Easy Apply questions... (1-2 min)"):
                                                try:
                                                    import asyncio
                                                    from platforms.linkedin import LinkedInPlatform
                                                    from platforms.base_platform import JobListing as BaseJobListing
                                                    from core.browser_agent import create_browser_agent
                                                    
                                                    job_listing = BaseJobListing(
                                                        id=str(job.id),
                                                        platform="linkedin",
                                                        title=job.title,
                                                        company=job.company,
                                                        location=job.location or "Remote",
                                                        url=job.url,
                                                        easy_apply=True,
                                                    )
                                                    
                                                    agent = create_browser_agent()
                                                    platform = LinkedInPlatform(agent, {})
                                                    
                                                    result_ea = asyncio.run(platform.scrape_easy_apply_questions(
                                                        job_listing,
                                                        resume_context=""
                                                    ))
                                                    
                                                    st.session_state[result_key] = result_ea
                                                    st.rerun()  # Only rerun after success to show results
                                                    
                                                except Exception as e:
                                                    st.error(f"Failed: {e}")
                                    else:
                                        # Show results if available
                                        ea_result = st.session_state[result_key]
                                        st.subheader("📋 Easy Apply Answers")
                                        
                                        if ea_result.get("success"):
                                            for q in ea_result.get("questions", []):
                                                conf_color = {"high": "🟢", "medium": "🟡", "low": "🔴"}.get(q.get("confidence", "medium"), "⚪")
                                                st.markdown(f"**{q.get('label')}**")
                                                st.code(q.get("suggested_answer", ""), language=None)
                                                st.caption(f"{conf_color} {q.get('confidence', 'medium')}")
                                        else:
                                            st.error(ea_result.get("error", "Unknown error"))
                                        
                                        if st.button("Clear", key=f"hist_clear_ea_{run.id}_{job.id}"):
                                            del st.session_state[result_key]
                                            st.rerun()

                            if job.bouncer_reason:
                                st.markdown("**Model Justification:**")
                                st.info(job.bouncer_reason)

                            st.divider()

    session.close()
    st.stop()  # Don't show the rest of the UI when viewing history
