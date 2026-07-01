# Candidate Transformer

A multi-source candidate data pipeline that ingests messy candidate information from **Recruiter CSV exports** and **GitHub profiles**, normalizes and merges them into a single canonical profile, and outputs clean, schema-valid JSON — shaped by a runtime configuration.

---

## Table of Contents

1. [Prerequisites](#prerequisites)
2. [Setup from Scratch](#setup-from-scratch)
3. [Folder Structure](#folder-structure)
4. [Running the Pipeline](#running-the-pipeline)
5. [Running Tests](#running-tests)
6. [Output Config System](#output-config-system)
7. [Input Formats](#input-formats)
8. [Architecture](#architecture)
9. [Design Decisions](#design-decisions)
10. [Deliberate Scope Cuts](#deliberate-scope-cuts)

---

## Prerequisites

- **Python 3.10+** (tested on 3.12)
- **pip** (comes bundled with Python)
- Internet access (only if using `--github` to call the GitHub REST API)
- _(Optional)_ A GitHub personal access token to avoid API rate limits

Verify your Python installation:

```powershell
python --version
```

---

## Setup from Scratch

Run these commands **once** to get the project ready on a fresh machine:

```powershell
# 1. Clone the repository
git clone https://github.com/nikghost17/candidate-transformer.git

# 2. Navigate into the project folder
cd candidate-transformer

# 3. Create a virtual environment
python -m venv venv

# 4. Activate the virtual environment (Windows PowerShell)
.\venv\Scripts\Activate.ps1

# 5. Install all dependencies
pip install -r requirements.txt
```

> **Note (macOS / Linux):** Activate with `source venv/bin/activate` instead.

After setup, your terminal prompt should show `(venv)` at the start, confirming the environment is active.

> **GitHub API (optional):** To avoid the 60 req/hr unauthenticated rate limit, set your token:
> ```powershell
> $env:GITHUB_TOKEN = "ghp_yourTokenHere"
> ```

---

## Folder Structure

```
candidate_transformer/
│
├── app.py                      # CLI entry point — runs the full pipeline
├── requirements.txt            # Pinned Python dependencies
├── .gitignore
│
├── input/
│   └── test_recruiter.csv      # Sample recruiter CSV with 6 candidate rows
│
├── output/                     # Generated at runtime (gitignored)
│   └── *.json
│
├── config/
│   ├── output_config.json      # Default config — all 11 canonical fields
│   └── custom_config.json      # Example slim config — 4 fields only
│
├── parsers/
│   ├── recruiter_csv.py        # Reads recruiter CSV → raw record dicts
│   └── github_api.py           # Calls GitHub REST API → raw record dict
│
├── merger/
│   └── merge.py                # Identity resolution, conflict resolution, normalization
│
├── normalizers/
│   ├── phone.py                # Normalizes phones to E.164 format
│   ├── skills.py               # Canonicalizes skill strings via alias map + RapidFuzz
│   ├── dates.py                # Normalizes dates to ISO 8601
│   └── country.py              # Country code / name resolution
│
├── confidence/
│   └── scorer.py               # Per-source, per-field confidence matrix + scoring functions
│
├── projection/
│   └── projector.py            # Maps canonical Candidate → final output shape per config
│
├── validators/
│   └── schema_validator.py     # Validates projected output against config schema
│
├── models/
│   └── candidate.py            # Pydantic models: Candidate, Skill, Location, Experience, etc.
│
└── tests/
    ├── test_merger.py          # 37 tests: dedup, conflict resolution, provenance, edge cases
    └── test_normalizers.py     # 3 tests: phone E.164, skill canonicalization, date ISO
```

---

## Running the Pipeline

> **Make sure the venv is active** (`.\venv\Scripts\Activate.ps1`) before running any command.

All commands are run from inside the `candidate_transformer/` folder.

### CSV only (most common)

```powershell
python app.py --csv input/test_recruiter.csv --output output/result.json
```

### GitHub profile only

```powershell
python app.py --github https://github.com/torvalds --output output/result.json
```

### Both sources merged (cross-source deduplication)

```powershell
python app.py --csv input/test_recruiter.csv --github https://github.com/torvalds --output output/result.json
```

### Custom output config (slim field set)

```powershell
python app.py --csv input/test_recruiter.csv --config config/custom_config.json --output output/custom_result.json
```

### Print output to terminal instead of a file

```powershell
python app.py --csv input/test_recruiter.csv
```

### All CLI flags

| Flag | Required | Description |
|------|----------|-------------|
| `--csv <path>` | At least one of `--csv` / `--github` | Path to recruiter CSV file |
| `--github <url>` | At least one of `--csv` / `--github` | GitHub profile URL |
| `--config <path>` | No (defaults to `config/output_config.json`) | Output shape config |
| `--output <path>` | No (defaults to stdout) | File path to write JSON output |

---

## Running Tests

```powershell
python -m pytest -v
```

Expected result: **47 tests, all passing** in under 1 second.

```
tests/test_merger.py::TestDeduplication::...       PASSED
tests/test_merger.py::TestConflictResolution::...  PASSED
tests/test_merger.py::TestListFields::...          PASSED
tests/test_merger.py::TestSkills::...              PASSED
tests/test_merger.py::TestLocationParsing::...     PASSED
tests/test_merger.py::TestLinks::...               PASSED
tests/test_merger.py::TestExperience::...          PASSED
tests/test_merger.py::TestEdgeCases::...           PASSED
tests/test_merger.py::TestProvenance::...          PASSED
tests/test_merger.py::TestOverallConfidence::...   PASSED
tests/test_merger.py::TestMultiSourceMerge::...    PASSED
tests/test_normalizers.py::...                     PASSED

47 passed in 0.63s
```

---

## Output Config System

The output shape is controlled by a JSON config file passed via `--config`. This lets you choose exactly which fields appear in the output, rename them, apply normalizers, and set missing-value policies.

### Config Format

```json
{
  "fields": [
    { "path": "<output_key>", "from": "<source_path>", "type": "<type>", "required": true, "normalize": "<normalizer>" }
  ],
  "include_confidence": true,
  "on_missing": "null"
}
```

### Field Definition Keys

| Key | Required | Description |
|-----|----------|-------------|
| `path` | ✅ | The key name in the output JSON |
| `from` | ❌ | Path to read from in the canonical record. Defaults to `path` |
| `type` | ❌ | Expected type: `string`, `number`, `array`, `object`, `string[]` |
| `required` | ❌ | If `true`, triggers the `on_missing` policy when value is absent |
| `normalize` | ❌ | Apply a normalizer: `"E164"` for phones, `"canonical"` for skills |

### Supported Path Syntax

| Pattern | Example | What It Does |
|---------|---------|-------------|
| Simple key | `"full_name"` | Reads `candidate.full_name` |
| Nested dot-path | `"location.city"` | Reads `candidate.location.city` |
| Array index | `"emails[0]"` | Reads the first email |
| List projection | `"skills[].name"` | Extracts `name` from every skill → returns a list |

### Global Settings

| Key | Values | Description |
|-----|--------|-------------|
| `on_missing` | `"null"` | Include the field with value `null` (default) |
| | `"omit"` | Skip the field entirely from the output |
| | `"error"` | Raise an error if a `required` field is missing |
| `include_confidence` | `true`/`false` | Attach `_overall_confidence` and `_provenance` to each record |

### Example: Default Config

`config/output_config.json` — includes all canonical fields:

```json
{
  "fields": [
    { "path": "candidate_id", "type": "string" },
    { "path": "full_name", "type": "string", "required": true },
    { "path": "primary_email", "from": "emails[0]", "type": "string", "required": true },
    { "path": "phone", "from": "phones[0]", "type": "string", "normalize": "E164" },
    { "path": "location", "type": "object" },
    { "path": "links", "type": "object" },
    { "path": "headline", "type": "string" },
    { "path": "years_experience", "type": "number" },
    { "path": "skills", "from": "skills[].name", "type": "string[]", "normalize": "canonical" },
    { "path": "experience", "type": "array" },
    { "path": "education", "type": "array" }
  ],
  "include_confidence": true,
  "on_missing": "null"
}
```

### Example: Custom Config (Field Subset + Renaming)

`config/custom_config.json` — only 4 fields:

```json
{
  "fields": [
    { "path": "full_name", "type": "string", "required": true },
    { "path": "primary_email", "from": "emails[0]", "type": "string", "required": true },
    { "path": "phone", "from": "phones[0]", "type": "string", "normalize": "E164" },
    { "path": "skills", "from": "skills[].name", "type": "string[]", "normalize": "canonical" }
  ],
  "include_confidence": true,
  "on_missing": "null"
}
```

### Writing Your Own Config

Create any JSON file following the format above. For example, to get only names and GitHub links:

```json
{
  "fields": [
    { "path": "name", "from": "full_name", "type": "string", "required": true },
    { "path": "github", "from": "links.github", "type": "string" }
  ],
  "include_confidence": false,
  "on_missing": "omit"
}
```

Then run:

```powershell
python app.py --csv input/test_recruiter.csv --config config/my_config.json --output output/result.json
```

---

## Input Formats

### Recruiter CSV

Standard CSV with headers. Column names are **case-insensitive** and whitespace-tolerant. Extra/unknown columns are silently ignored.

| Column | Maps to | Notes |
|--------|---------|-------|
| `Name` | `full_name` | |
| `Email` | `emails[]` | Lowercased, deduped |
| `Phone` | `phones[]` | Normalized to E.164 |
| `Current_Company` | `experience[].company` | |
| `Title` | `headline` + `experience[].title` | |
| `Location` | `location` | Free-text, parsed into city/region/country |
| `Skills` | `skills[]` | Comma-separated, canonicalized |
| `LinkedIn` | `links.linkedin` | URL |
| `Years_Experience` | `years_experience` | Numeric (also accepts `YOE`, `Experience_Years`) |
| `Education` | `education[].institution` | Also accepts `Institution`, `University` |
| `Degree` | `education[].degree` | |
| `Field_Of_Study` | `education[].field_of_study` | Also accepts `Major` |
| `Graduation_Year` | `education[].end_year` | Also accepts `End_Year` |

> **Note:** You don't need all columns. The pipeline handles any subset gracefully — missing columns become `null`, never crash.

Example (minimal — just 3 columns):
```csv
Name,Email,Phone
Linus Torvalds,torvalds@linux-foundation.org,(555) 123-4567
```

Example (full — all columns):
```csv
Name,Email,Phone,Current_Company,Title,Location,Skills,LinkedIn,Years_Experience,Education,Degree,Field_Of_Study
Linus Torvalds,torvalds@linux-foundation.org,(555) 123-4567,Linux Foundation,Creator of Linux,"Portland, OR","C, Assembly, Git",https://linkedin.com/in/torvalds,30,University of Helsinki,MSc,Computer Science
```

### GitHub Profile URL

Pass a public GitHub profile URL via `--github`. The parser calls the GitHub REST API to extract:

| API Field | Maps to |
|-----------|---------|
| `name` | `full_name` |
| `email` | `emails[]` |
| `bio` | `headline` |
| `location` | `location` (parsed into city/region/country) |
| `html_url` | `links.github` |
| `blog` | `links.portfolio` |
| Repo languages | `skills[]` (canonicalized) |

---

## Architecture

```
┌──────────────────────────────────────────────────────────────────┐
│                        CLI  (app.py)                             │
│  --csv input/file.csv  --github https://github.com/user          │
│  --config config/output_config.json  --output output/result.json │
└────────┬─────────────────────────────────────────────────────────┘
         │
         ▼
┌─────────────────────┐     ┌─────────────────────┐
│  Recruiter CSV      │     │  GitHub API          │
│  Parser             │     │  Parser              │
│  (structured)       │     │  (unstructured)      │
└────────┬────────────┘     └────────┬─────────────┘
         │    raw records            │   raw records
         └──────────┬────────────────┘
                    ▼
         ┌──────────────────────┐
         │  Merger              │
         │  • identity resolve  │──── Confidence Scorer
         │  • conflict resolve  │     (per-source, per-field)
         │  • normalize         │──── Phone / Skills / Date
         │  • provenance track  │     Normalizers
         └──────────┬───────────┘
                    │  canonical Candidate objects
                    ▼
         ┌──────────────────────┐
         │  Projector           │
         │  • field selection   │──── Runtime JSON Config
         │  • rename / remap    │
         │  • per-field normalize│
         │  • on_missing policy │
         └──────────┬───────────┘
                    ▼
         ┌──────────────────────┐
         │  Schema Validator    │
         │  • type checking     │
         │  • required fields   │
         └──────────┬───────────┘
                    ▼
              JSON Output
```

---

## Design Decisions

1. **Confidence-based conflict resolution**: When CSV and GitHub disagree on a field value, the source with the higher per-field confidence score wins. When scores tie, the source with the higher trust tier wins (CSV: 0.85 > GitHub: 0.70).

2. **Provenance for every field**: Every field in the output can be traced back to its source and extraction method. This makes the output deterministic and explainable.

3. **Normalization at merge time**: Phones and skills are normalized _before_ they enter the canonical record, not at output time. This ensures deduplication works correctly (e.g., `(555) 123-4567` and `555-123-4567` are recognized as the same phone).

4. **Identity resolution**: Primary match is by email (exact, case-insensitive). Fallback is by normalized E.164 phone number. Name is deliberately **not** used as a match key — two different people can share the same name (e.g. "John Smith"), which would cause incorrect merges. Records with only a name (no email, no phone) are kept as standalone candidates; nothing is silently dropped.

5. **Experience derivation**: CSV `current_company` + `title` are composed into an `experience[]` entry, since CSVs don't have a structured experience field but this data is too valuable to discard.

6. **Multi-source skill confidence boost**: When two sources both report the same skill, the confidence is boosted by `+0.05` per additional source, capped at 1.0. This rewards corroborated signals.

---

## Deliberate Scope Cuts

These were left out under time pressure, documented honestly:

- **ATS JSON parser**: Stubbed but not implemented. Would require field-name variant mapping for semi-structured ATS exports.
- **Resume parser (PDF/DOCX)**: Would require `pdfminer`/`python-docx` and NLP-based section extraction. Significant complexity.
- **LinkedIn parser**: No public API available; scraping is unreliable and violates ToS.
- **Fuzzy name matching**: Would allow merging "Bob Smith" with "Robert Smith" but risks false merges. Even exact name matching was removed — phone is now the fallback key.
