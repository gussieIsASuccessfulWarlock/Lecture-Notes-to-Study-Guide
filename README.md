# Lecture Notes to Study Guide

Converts handwritten/typed lecture note PDFs into a polished, formatted study guide using Claude's vision API. The pipeline reads PDF scans, has Claude analyze each page and rewrite the content as clean markdown with KaTeX math and generated matplotlib graphics, then renders everything into a styled HTML/PDF document.

Built for a Linear Algebra / Data Science course, but the approach works for any lecture notes.

## How it works

1. **PDF to PNG** — `main.py` converts each day's PDF into page images using `pdftoppm`
2. **Vision + agentic loop** — Each day's images are sent to Claude, which analyzes the handwritten notes and produces structured markdown. Claude can call tools to generate matplotlib graphs, validate KaTeX math, and reference previously processed days for continuity
3. **HTML/PDF rendering** — `generate-pdf.js` combines all the markdown outputs into a single styled HTML document with KaTeX math rendering, then uses Puppeteer to produce a PDF

## Setup

### Prerequisites

- Python 3.10+
- Node.js 18+
- `pdftoppm` (from `poppler-utils`)

### Install

```bash
# Python dependencies
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Node dependencies
npm install

# Environment
cp .env.example .env
# Add your Anthropic API key to .env
```

### Input

Place your lecture note PDFs in the `pdfs/` directory, named `d{number}.pdf` (e.g., `d2.pdf`, `d3.pdf`).

### Run

```bash
# Step 1: Process notes with Claude
python main.py

# Step 2: Generate the final HTML + PDF
node generate-pdf.js
```

Outputs go to `outputs/` (markdown + images) and the final `notes.pdf` / `notes.html` in the project root.
