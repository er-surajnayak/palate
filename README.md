# Palate by NayakLabs

**Palate** is an AI-powered conversational restaurant menu platform delivered as a mobile-first PWA.

## Phase 1: Real-World Menu Ingestion (Current)

Phase 1 establishes the repository foundation, a universal database-independent Pydantic menu schema, a reusable multimodal Gemini extraction pipeline, and a local review/correction utility.

### Project Structure

```text
palate/
├── backend/app/
│   ├── core/                # Environment-driven configuration
│   ├── providers/           # Multimodal Gemini extractor (google-genai)
│   ├── schemas/             # Universal menu & extraction report Pydantic schemas
│   └── services/ingestion/  # Image validator, cache, merger, pipeline, CLI, reviewer
├── frontend/                # Reserved for future Next.js PWA
├── experiments/             # Reserved for prototyping
├── datasets/
│   ├── raw/                 # Excluded from git (original restaurant menu images)
│   └── processed/           # Excluded from git (extracted JSON & reports)
├── tests/                   # Automated pytest suite (mocked Gemini responses)
├── docs/                    # Architecture & phase documentation
├── .env.example
├── requirements.txt
└── pyproject.toml
```

### Setup

1. Create/activate the Python 3.12 virtual environment and install dependencies:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

2. Configure environment variables:

```bash
cp .env.example .env
# Set GEMINI_API_KEY in .env (uses free-tier multimodal gemini-2.5-flash by default)
```

3. Place the Cafe Stories menu images in `datasets/raw/cafe-stories/`.

### Running the Ingestion Pipeline

```bash
.venv/bin/python -m backend.app.services.ingestion.cli \
  --restaurant-id cafe-stories \
  --restaurant-name "Cafe Stories" \
  --input-dir datasets/raw/cafe-stories \
  --output-dir datasets/processed/cafe-stories
```

### Reviewing and Correcting Extracted Menus

```bash
.venv/bin/python -m backend.app.services.ingestion.reviewer \
  datasets/processed/cafe-stories/menu.json
```

### Running Tests

```bash
.venv/bin/pytest -v
```
