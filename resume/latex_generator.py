"""Generate LaTeX resume from structured data."""

import os
import subprocess
import tempfile
import shutil
import logging
from typing import Dict, List, Any, Optional
from pathlib import Path

logger = logging.getLogger(__name__)


class LaTeXResumeGenerator:
    """Generate LaTeX resume from parsed resume data."""

    def __init__(self, template: str = "modern"):
        """Initialize generator with template style."""
        self.template = template

    def generate(self, resume_data: Dict[str, Any]) -> str:
        """Generate LaTeX code from resume data."""
        if self.template == "modern":
            return self._generate_modern(resume_data)
        else:
            return self._generate_simple(resume_data)

    def _escape_latex(self, text: str) -> str:
        """Escape special LaTeX characters."""
        if not text:
            return ""
        replacements = {
            "&": r"\&",
            "%": r"\%",
            "$": r"\$",
            "#": r"\#",
            "_": r"\_",
            "{": r"\{",
            "}": r"\}",
            "~": r"\textasciitilde{}",
            "^": r"\^{}",
        }
        for old, new in replacements.items():
            text = text.replace(old, new)
        return text

    def _generate_modern(self, data: Dict[str, Any]) -> str:
        """Generate a modern-style LaTeX resume."""
        name = self._escape_latex(data.get("name", "Your Name"))
        email = self._escape_latex(data.get("email", ""))
        phone = self._escape_latex(data.get("phone", ""))
        linkedin = self._escape_latex(data.get("linkedin", ""))
        github = self._escape_latex(data.get("github", ""))

        latex = r"""\documentclass[11pt,a4paper]{article}

% Packages
\usepackage[margin=0.75in]{geometry}
\usepackage{enumitem}
\usepackage{hyperref}
\usepackage{titlesec}
\usepackage{xcolor}
\IfFileExists{fontawesome5.sty}{
    \usepackage{fontawesome5}
}{
    % Fallback when texlive-fontawesome isn't installed
    \newcommand{\faEnvelope}{}
    \newcommand{\faPhone}{}
    \newcommand{\faLinkedin}{}
    \newcommand{\faGithub}{}
}

% Colors
\definecolor{primary}{RGB}{0, 79, 144}
\definecolor{gray}{RGB}{100, 100, 100}

% Formatting
\pagestyle{empty}
\setlength{\parindent}{0pt}
\titleformat{\section}{\large\bfseries\color{primary}}{}{0em}{}[\titlerule]
\titlespacing*{\section}{0pt}{12pt}{6pt}

% Commands
\newcommand{\entry}[4]{
    \textbf{#1} \hfill #2 \\
    \textit{#3} \hfill \textit{#4}
}

\begin{document}

% Header
\begin{center}
    {\LARGE\bfseries """ + name + r"""}\\[4pt]
"""

        # Contact line
        contact_parts = []
        if email:
            contact_parts.append(r"\href{mailto:" + email + r"}{\faEnvelope\ " + email + r"}")
        if phone:
            contact_parts.append(r"\faPhone\ " + phone)
        if linkedin:
            contact_parts.append(r"\href{https://" + linkedin + r"}{\faLinkedin\ LinkedIn}")
        if github:
            contact_parts.append(r"\href{https://" + github + r"}{\faGithub\ GitHub}")

        if contact_parts:
            latex += "    " + " $|$ ".join(contact_parts) + r"\\" + "\n"

        latex += r"""\end{center}

"""

        # Summary
        summary = data.get("summary", "")
        if summary:
            latex += r"""\section{Summary}
""" + self._escape_latex(summary) + r"""

"""

        # Education
        education = data.get("education", [])
        if education:
            latex += r"""\section{Education}
"""
            for edu in education:
                degree = self._escape_latex(edu.get("degree", ""))
                institution = self._escape_latex(edu.get("institution", ""))
                date_range = self._escape_latex(edu.get("date_range", ""))
                gpa = self._escape_latex(edu.get("gpa", ""))

                latex += r"\entry{" + degree + r"}{" + date_range + r"}{" + institution + r"}{" + (f"GPA: {gpa}" if gpa else "") + r"}" + "\n\n"

        # Experience
        experience = data.get("experience", [])
        if experience:
            latex += r"""\section{Experience}
"""
            for exp in experience:
                title = self._escape_latex(exp.get("title", ""))
                org = self._escape_latex(exp.get("organization", ""))
                date_range = self._escape_latex(exp.get("date_range", ""))
                bullets = exp.get("bullets", [])

                latex += r"\entry{" + title + r"}{" + date_range + r"}{" + org + r"}{}" + "\n"
                if bullets:
                    latex += r"\begin{itemize}[leftmargin=*, nosep]" + "\n"
                    for bullet in bullets[:5]:  # Limit to 5 bullets
                        latex += r"    \item " + self._escape_latex(bullet) + "\n"
                    latex += r"\end{itemize}" + "\n"
                latex += "\n"

        # Projects
        projects = data.get("projects", [])
        if projects:
            latex += r"""\section{Projects}
"""
            for proj in projects:
                name = self._escape_latex(proj.get("name", ""))
                desc = self._escape_latex(proj.get("description", ""))
                techs = proj.get("technologies", [])

                latex += r"\textbf{" + name + r"}"
                if techs:
                    latex += r" \textit{(" + ", ".join(self._escape_latex(t) for t in techs[:5]) + r")}"
                latex += "\n"
                if desc:
                    latex += r"\begin{itemize}[leftmargin=*, nosep]" + "\n"
                    latex += r"    \item " + desc[:300] + "\n"
                    latex += r"\end{itemize}" + "\n"
                latex += "\n"

        # Skills
        skills = data.get("skills", {})
        if skills:
            latex += r"""\section{Skills}
\begin{itemize}[leftmargin=*, nosep]
"""
            for category, skill_list in skills.items():
                if skill_list:
                    latex += r"    \item \textbf{" + self._escape_latex(category) + r":} "
                    latex += ", ".join(self._escape_latex(s) for s in skill_list[:10])
                    latex += "\n"
            latex += r"""\end{itemize}

"""

        # Certifications
        certs = data.get("certifications", [])
        if certs:
            latex += r"""\section{Certifications}
\begin{itemize}[leftmargin=*, nosep]
"""
            for cert in certs[:5]:
                latex += r"    \item " + self._escape_latex(cert) + "\n"
            latex += r"""\end{itemize}

"""

        latex += r"""\end{document}
"""
        return latex

    def _generate_simple(self, data: Dict[str, Any]) -> str:
        """Generate a simple LaTeX resume."""
        # Simplified version without fancy packages
        name = self._escape_latex(data.get("name", "Your Name"))
        email = self._escape_latex(data.get("email", ""))

        latex = r"""\documentclass[11pt]{article}
\usepackage[margin=1in]{geometry}
\usepackage{enumitem}
\pagestyle{empty}

\begin{document}

\begin{center}
{\Large\textbf{""" + name + r"""}}\\
""" + email + r"""
\end{center}

"""
        # Add sections similarly but simpler
        experience = data.get("experience", [])
        if experience:
            latex += r"""\section*{Experience}
"""
            for exp in experience:
                title = self._escape_latex(exp.get("title", ""))
                org = self._escape_latex(exp.get("organization", ""))
                latex += r"\textbf{" + title + r"} -- " + org + r"\\" + "\n"

        skills = data.get("skills", {})
        if skills:
            latex += r"""\section*{Skills}
"""
            all_skills = []
            for skill_list in skills.values():
                all_skills.extend(skill_list)
            latex += ", ".join(self._escape_latex(s) for s in all_skills[:20]) + "\n"

        latex += r"""\end{document}
"""
        return latex


def generate_latex_resume(resume_data: Dict[str, Any], output_path: str = None, template: str = "modern") -> str:
    """Generate LaTeX resume and optionally save to file."""
    generator = LaTeXResumeGenerator(template)
    latex_content = generator.generate(resume_data)

    if output_path:
        with open(output_path, "w") as f:
            f.write(latex_content)

    return latex_content


def compile_latex_to_pdf(latex_path: str, output_path: Optional[str] = None) -> Optional[str]:
    """
    Compile a LaTeX file to PDF using pdflatex.

    Args:
        latex_path: Path to the .tex file
        output_path: Optional output path for PDF. If None, uses same name as tex file.

    Returns:
        Path to the generated PDF, or None if compilation failed.
    """
    latex_path = Path(latex_path)

    if not latex_path.exists():
        logger.error(f"LaTeX file not found: {latex_path}")
        return None

    # Determine output path
    if output_path:
        pdf_path = Path(output_path)
    else:
        pdf_path = latex_path.with_suffix('.pdf')

    # Determine LaTeX engine
    engine = os.getenv("LATEX_ENGINE", "pdflatex")

    # Create a temporary directory for compilation
    with tempfile.TemporaryDirectory() as temp_dir:
        temp_dir = Path(temp_dir)
        temp_tex = temp_dir / latex_path.name

        # Copy tex file to temp dir
        shutil.copy(latex_path, temp_tex)

        # Copy any .cls, .sty, .bst files from source directory (dependencies)
        source_dir = latex_path.parent
        for ext in ['*.cls', '*.sty', '*.bst', '*.bib']:
            for dep_file in source_dir.glob(ext):
                shutil.copy(dep_file, temp_dir / dep_file.name)

        # Also check project's data/ directory for common class files
        project_data_dir = Path(__file__).parent.parent / 'data'
        if project_data_dir.exists():
            for ext in ['*.cls', '*.sty']:
                for dep_file in project_data_dir.glob(ext):
                    dest = temp_dir / dep_file.name
                    if not dest.exists():  # Don't overwrite if already copied
                        shutil.copy(dep_file, dest)

        def run_engine_twice() -> Optional[subprocess.CompletedProcess]:
            last: Optional[subprocess.CompletedProcess] = None
            for i in range(2):
                result = subprocess.run(
                    [
                        engine,
                        "-interaction=nonstopmode",
                        "-halt-on-error",
                        "-file-line-error",
                        temp_tex.name,
                    ],
                    cwd=temp_dir,
                    capture_output=True,
                    text=True,
                    timeout=60,
                )
                last = result

                if result.returncode != 0:
                    snippet = (result.stderr or result.stdout or "")[:2000]
                    if i == 1:
                        logger.warning(f"{engine} warning (may still work): {snippet}")
                    else:
                        logger.warning(f"{engine} run {i+1} returned {result.returncode}: {snippet}")
            return last

        def ensure_fontawesome_fallback():
            content = temp_tex.read_text(errors="ignore")
            if "\\usepackage{fontawesome5}" in content:
                content = content.replace(
                    "\\usepackage{fontawesome5}",
                    "\\IfFileExists{fontawesome5.sty}{%\n"
                    "    \\usepackage{fontawesome5}\n"
                    "}{%\n"
                    "    \\newcommand{\\faEnvelope}{}\n"
                    "    \\newcommand{\\faPhone}{}\n"
                    "    \\newcommand{\\faLinkedin}{}\n"
                    "    \\newcommand{\\faGithub}{}\n"
                    "}\n",
                )
                temp_tex.write_text(content)
                return

            anchor = "\\usepackage{titlesec}"
            if anchor in content:
                content = content.replace(
                    anchor,
                    anchor
                    + "\n"
                    + "\\IfFileExists{fontawesome5.sty}{%\n"
                    + "    \\usepackage{fontawesome5}\n"
                    + "}{%\n"
                    + "    \\newcommand{\\faEnvelope}{}\n"
                    + "    \\newcommand{\\faPhone}{}\n"
                    + "    \\newcommand{\\faLinkedin}{}\n"
                    + "    \\newcommand{\\faGithub}{}\n"
                    + "}\n",
                )
                temp_tex.write_text(content)

        try:
            last_result = run_engine_twice()

            # Check if PDF was generated
            temp_pdf = temp_tex.with_suffix('.pdf')
            if temp_pdf.exists():
                # Move PDF to output location
                shutil.move(str(temp_pdf), str(pdf_path))
                logger.info(f"PDF generated: {pdf_path}")
                return str(pdf_path)
            else:
                combined = ((last_result.stderr if last_result else "") or "") + "\n" + ((last_result.stdout if last_result else "") or "")
                if "fontawesome5.sty" in combined and "not found" in combined.lower():
                    logger.warning("Missing fontawesome5 package detected; retrying with fallback definitions")
                    ensure_fontawesome_fallback()
                    last_result = run_engine_twice()
                    temp_pdf = temp_tex.with_suffix(".pdf")
                    if temp_pdf.exists():
                        shutil.move(str(temp_pdf), str(pdf_path))
                        logger.info(f"PDF generated: {pdf_path}")
                        return str(pdf_path)

                snippet = ""
                if last_result is not None:
                    snippet = (last_result.stderr or last_result.stdout or "")[:4000]
                logger.error(f"PDF not generated - check LaTeX errors. {snippet}")

                # Persist compilation artifacts for debugging
                try:
                    debug_root = Path(__file__).parent.parent / "data" / "latex_failed"
                    debug_root.mkdir(parents=True, exist_ok=True)
                    debug_dir = debug_root / f"{latex_path.stem}-{int(__import__('time').time())}"
                    shutil.copytree(temp_dir, debug_dir, dirs_exist_ok=True)
                    logger.error(f"Saved LaTeX failure artifacts to: {debug_dir}")
                except Exception as exc:
                    logger.warning(f"Failed to persist LaTeX debug artifacts: {exc}")
                return None

        except subprocess.TimeoutExpired:
            logger.error(f"{engine} timed out")
            return None
        except FileNotFoundError:
            logger.error(f"{engine} not found - is texlive installed?")
            return None
        except Exception as e:
            logger.error(f"PDF compilation failed: {e}")
            return None


def latex_string_to_pdf(latex_content: str, output_path: str) -> Optional[str]:
    """
    Compile LaTeX string directly to PDF.

    Args:
        latex_content: The LaTeX source code as a string
        output_path: Path where to save the PDF

    Returns:
        Path to the generated PDF, or None if compilation failed.
    """
    with tempfile.NamedTemporaryFile(mode='w', suffix='.tex', delete=False) as f:
        f.write(latex_content)
        temp_tex = f.name

    try:
        result = compile_latex_to_pdf(temp_tex, output_path)
        return result
    finally:
        # Clean up temp file
        Path(temp_tex).unlink(missing_ok=True)
