% resume.cls - Custom Resume Class
\NeedsTeXFormat{LaTeX2e}
\ProvidesClass{resume}[2024/01/01 Resume Class]

\LoadClass[11pt,letterpaper]{article}

\RequirePackage{parskip}
\RequirePackage{array}
\RequirePackage{ifthen}
\RequirePackage{hyperref}

\pagestyle{empty}

% Name command
\def\name#1{\def\@name{#1}}
\def\@name{}

% Address command (supports multiple)
\let\@addressone\relax
\let\@addresstwo\relax
\let\@addressthree\relax

\def\address#1{
  \@ifundefined{@addressone}{
    \def\@addressone{#1}
  }{
    \@ifundefined{@addresstwo}{
      \def\@addresstwo{#1}
    }{
      \def\@addressthree{#1}
    }
  }
}

% Print the heading
\def\@printname{
  \begingroup
    \hfil{\MakeUppercase{\LARGE\bf \@name}}\hfil
    \par\smallskip
  \endgroup
}

\def\@printaddress#1{
  \begingroup
    \centerline{#1}
  \endgroup
}

\let\ori@document=\document
\renewcommand{\document}{
  \ori@document
  \@printname
  \@ifundefined{@addressone}{}{\@printaddress{\@addressone}}
  \@ifundefined{@addresstwo}{}{\@printaddress{\@addresstwo}}
  \@ifundefined{@addressthree}{}{\@printaddress{\@addressthree}}
}

% Section formatting
\newenvironment{rSection}[1]{
  \sectionskip
  \MakeUppercase{\bf #1}
  \sectionlineskip
  \hrule
  \begin{list}{}{
    \setlength{\leftmargin}{1.5em}
  }
  \item[]
}{
  \end{list}
}

% Subsection for work experience
\newenvironment{rSubsection}[4]{
  {\bf #1} \hfill {#2}
  \ifthenelse{\equal{#3}{}}{}{
    \\
    {\em #3} \hfill {\em #4}
  }
  \smallskip
  \begin{list}{$\cdot$}{\leftmargin=0em}
    \itemsep -0.5em \vspace{-0.5em}
}{
  \end{list}
  \vspace{0.5em}
}

\def\sectionskip{\medskip}
\def\sectionlineskip{\medskip}
