"""Simple Streamlit UI for CV Bot."""

import streamlit as st
import asyncio
import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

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
    st.header("Generated CVs History")

    if st.button("← Back to Main"):
        st.session_state.show_history = False
        st.rerun()

    st.divider()

    # List all tailored CVs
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

    st.stop()  # Don't show the rest of the UI when viewing history
