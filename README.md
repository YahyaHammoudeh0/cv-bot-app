# CV Bot

Automated job search and application assistant. Upload your resume, get AI-suggested job titles, search LinkedIn, and generate tailored cover letters and CVs.

## Features

- **Resume Parsing**: Upload PDF or LaTeX resumes
- **AI Job Suggestions**: Get relevant job title suggestions based on your skills
- **LinkedIn Search**: Automated job search with pagination
- **Smart Filtering**: Filter jobs by match score and Easy Apply
- **Cover Letter Generation**: AI-generated cover letters for each job
- **CV Tailoring**: Automatically tailor your CV for specific jobs
- **PDF Export**: Download tailored CVs as PDF or LaTeX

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
- OpenAI or Anthropic API key

## Environment Variables

Create a `.env` file:

```env
OPENAI_API_KEY=sk-...
# or
ANTHROPIC_API_KEY=sk-ant-...
```

## Usage

1. **Upload Resume**: Upload your PDF or LaTeX resume
2. **Login to LinkedIn**: A browser window will open - log in to LinkedIn
3. **Select Job Titles**: Choose from AI-suggested titles or add custom ones
4. **Search**: The bot searches LinkedIn and filters relevant jobs
5. **Review & Download**: View matches, download cover letters and tailored CVs

## Project Structure

```
cv-bot/
├── ui/app.py              # Streamlit web interface
├── pipeline/
│   ├── dynamic_search.py  # Main search pipeline
│   └── job_suggester.py   # AI job title suggestions
├── platforms/
│   └── linkedin_fast.py   # LinkedIn scraper
├── resume/
│   ├── latex_parser.py    # Parse LaTeX resumes
│   ├── pdf_parser.py      # Parse PDF resumes
│   └── latex_generator.py # Generate LaTeX + PDF
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
└── run.sh
```

## License

MIT
