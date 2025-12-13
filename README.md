# CV Bot

Automated job search and application assistant. Upload your resume, get AI-suggested job titles, search LinkedIn, and generate tailored cover letters and CVs. Now with **Easy Apply automation** - scrape application questions, auto-generate answers, and submit with one click.

## Features

- **Resume Parsing**: Upload PDF or LaTeX resumes
- **AI Job Suggestions**: Get relevant job title suggestions based on your skills
- **LinkedIn Search**: Automated job search with pagination
- **Smart Filtering**: Filter jobs by match score and Easy Apply availability
- **Cover Letter Generation**: AI-generated cover letters for each job
- **CV Tailoring**: Automatically tailor your CV for specific jobs (preserves your template style)
- **PDF Export**: Download tailored CVs as PDF or LaTeX

### Easy Apply Automation (New!)

- **Question Scraping**: Automatically extract all Easy Apply form questions
- **Smart Answer Generation**: Answers generated from your resume, profile, and learned responses
- **Review & Edit**: Preview all answers before submitting - edit any that need correction
- **One-Click Submit**: Submit applications directly from the UI with visible browser
- **Learning System**: Remembers your corrections for future applications
- **Work Authorization**: Configure your visa status per country (50+ countries supported)

## Quick Start

### Local Setup

```bash
# Clone the repo
git clone https://github.com/YOUR_USERNAME/cv-bot.git
cd cv-bot

# Run the startup script
./run.sh
```

### Docker

```bash
# Build and run
docker-compose up --build

# Access at http://localhost:8501
```

### Manual Setup

```bash
# Create virtual environment
python3 -m venv venv
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Install Playwright browsers
playwright install chromium

# Run
streamlit run ui/app.py
```

## Requirements

- Python 3.10+
- Chrome/Chromium browser
- LaTeX (texlive) for PDF generation
- OpenRouter API key (for AI features)

## Environment Variables

Set your API key in the sidebar, or create a `.env` file:

```env
OPENROUTER_API_KEY=sk-or-...
```

## Usage

1. **Upload Resume**: Upload your PDF or LaTeX resume
2. **Login to LinkedIn**: A browser window will open - log in to LinkedIn
3. **Select Job Titles**: Choose from AI-suggested titles or add custom ones
4. **Search**: The bot searches LinkedIn and filters relevant jobs
5. **Review & Download**: View matches, download cover letters and tailored CVs

### Easy Apply Flow

1. **Set Up Profile**: In the sidebar, add your phone number and work authorization for relevant countries
2. **Find Jobs**: Run a search to find matching jobs with Easy Apply
3. **Preview Questions**: Click "Preview Questions & Prepare Application" on any Easy Apply job
4. **Review Answers**: Edit any auto-generated answers that need correction
5. **Submit**: Click "Submit Application" - watch the browser fill and submit the form

## Project Structure

```
cv-bot/
├── ui/app.py                    # Streamlit web interface
├── pipeline/
│   ├── dynamic_search.py        # Main search pipeline
│   ├── job_suggester.py         # AI job title suggestions
│   ├── answer_generator.py      # Easy Apply answer generation
│   └── resume_inference.py      # Extract data from resume
├── platforms/
│   ├── linkedin_fast.py         # LinkedIn job scraper
│   └── linkedin_easy_apply.py   # Easy Apply form automation
├── resume/
│   ├── latex_parser.py          # Parse LaTeX resumes
│   ├── pdf_parser.py            # Parse PDF resumes
│   ├── resume_tailor.py         # Tailor CV for jobs
│   └── latex_generator.py       # Generate LaTeX + PDF
├── database/
│   └── models.py                # SQLAlchemy models (jobs, applications, profiles)
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
└── run.sh
```

## Database

CV Bot uses SQLite to track:
- **Jobs**: All discovered jobs with bouncer analysis
- **Applications**: Submitted applications with status tracking
- **User Profile**: Your contact info and work authorization per country
- **Learned Answers**: Question-answer pairs learned from your corrections

## License

MIT
