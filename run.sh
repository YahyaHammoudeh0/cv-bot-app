#!/bin/bash
# CV Bot - Startup Script

set -e

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

echo -e "${GREEN}CV Bot - Automated Job Search${NC}"
echo "================================"

# Check for Docker
if command -v docker &> /dev/null; then
    echo -e "${GREEN}✓${NC} Docker found"

    read -p "Run with Docker? (y/n): " use_docker
    if [[ $use_docker == "y" || $use_docker == "Y" ]]; then
        echo "Building Docker image..."
        docker-compose build

        echo "Starting CV Bot..."
        docker-compose up -d

        echo -e "\n${GREEN}CV Bot is running!${NC}"
        echo "Open http://localhost:8501 in your browser"
        echo ""
        echo "To stop: docker-compose down"
        echo "To view logs: docker-compose logs -f"
        exit 0
    fi
fi

# Run locally
echo "Running locally..."

# Check Python
if ! command -v python3 &> /dev/null; then
    echo -e "${RED}Error: Python 3 not found${NC}"
    exit 1
fi

# Check/create virtual environment
if [ ! -d "venv" ]; then
    echo "Creating virtual environment..."
    python3 -m venv venv
fi

# Activate venv
source venv/bin/activate

# Install dependencies
echo "Installing dependencies..."
pip install -q -r requirements.txt

# Install Playwright browsers
if ! python -c "from playwright.sync_api import sync_playwright" 2>/dev/null; then
    echo "Installing Playwright browsers..."
    playwright install chromium
fi

# Check for pdflatex
if ! command -v pdflatex &> /dev/null; then
    echo -e "${YELLOW}Warning: pdflatex not found - PDF generation won't work${NC}"
    echo "Install with: sudo dnf install texlive-scheme-basic texlive-latex-extra"
fi

# Clean up browser lock
rm -f data/browser_profile/SingletonLock 2>/dev/null

# Create data directories
mkdir -p data/browser_profile data/output

# Run Streamlit
echo -e "\n${GREEN}Starting CV Bot...${NC}"
echo "Open http://localhost:8501 in your browser"
echo "Press Ctrl+C to stop"
echo ""

streamlit run ui/app.py --server.port 8501
