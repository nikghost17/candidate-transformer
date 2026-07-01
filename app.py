"""
Candidate Transformer — CLI Entry Point
----------------------------------------
A command-line tool that runs the full candidate data pipeline:
  1. Parse inputs (CSV, GitHub API)
  2. Normalize & merge into canonical profiles
  3. Project output using a runtime JSON config
  4. Validate the result
  5. Output the JSON

Usage Examples:
  python app.py --csv input/test_recruiter.csv
  python app.py --github https://github.com/torvalds
  python app.py --csv input/test_recruiter.csv --github https://github.com/torvalds
  python app.py --csv input/test_recruiter.csv --config config/custom_config.json
  python app.py --csv input/test_recruiter.csv --output output/result.json
"""

import argparse
import json
import os
import sys

from parsers.recruiter_csv import RecruiterCSVParser
from parsers.github_api import GitHubAPIParser
from merger.merge import CandidateMerger
from projection.projector import Projector
from validators.schema_validator import SchemaValidator


def main():
    parser = argparse.ArgumentParser(
        description="Multi-Source Candidate Data Transformer",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python app.py --csv input/test_recruiter.csv
  python app.py --github https://github.com/torvalds
  python app.py --csv input/test_recruiter.csv --github https://github.com/torvalds
  python app.py --csv input/test_recruiter.csv --config config/custom_config.json
  python app.py --csv input/test_recruiter.csv --output output/result.json
        """,
    )
    parser.add_argument("--csv", type=str, help="Path to the Recruiter CSV file")
    parser.add_argument("--github", type=str, help="GitHub Profile URL (e.g., https://github.com/torvalds)")
    parser.add_argument("--config", type=str, default="config/output_config.json", help="Path to the output JSON config")
    parser.add_argument("--output", type=str, help="Optional: path to write the output JSON file")

    args = parser.parse_args()
    raw_records = []

    # -----------------------------------------
    # 1. Extraction Layer
    # -----------------------------------------
    if args.csv:
        print(f"[Pipeline] Parsing CSV: {args.csv}", file=sys.stderr)
        csv_parser = RecruiterCSVParser(args.csv)
        csv_records = csv_parser.parse()
        print(f"[Pipeline]   → Extracted {len(csv_records)} records from CSV", file=sys.stderr)
        raw_records.extend(csv_records)

    if args.github:
        print(f"[Pipeline] Parsing GitHub API: {args.github}", file=sys.stderr)
        token = os.environ.get("GITHUB_TOKEN")
        gh_parser = GitHubAPIParser(args.github, api_token=token)
        gh_records = gh_parser.parse()
        print(f"[Pipeline]   → Extracted {len(gh_records)} records from GitHub", file=sys.stderr)
        raw_records.extend(gh_records)

    if not raw_records:
        print("[Pipeline] No input sources provided or no data extracted. Use --csv or --github.", file=sys.stderr)
        sys.exit(1)

    print(f"[Pipeline] Total raw records: {len(raw_records)}", file=sys.stderr)

    # -----------------------------------------
    # 2. Normalization & Merge Layer
    # -----------------------------------------
    print("[Pipeline] Normalizing and merging candidate records...", file=sys.stderr)
    merger = CandidateMerger()
    canonical_candidates = merger.process_records(raw_records)
    print(f"[Pipeline]   → Merged into {len(canonical_candidates)} unique candidates", file=sys.stderr)

    # -----------------------------------------
    # 3. Projection Layer
    # -----------------------------------------
    print(f"[Pipeline] Applying configuration from: {args.config}", file=sys.stderr)
    try:
        with open(args.config, "r") as f:
            config = json.load(f)
    except FileNotFoundError:
        print(f"[Pipeline] Error: Config file not found at {args.config}", file=sys.stderr)
        sys.exit(1)
    except json.JSONDecodeError as e:
        print(f"[Pipeline] Error: Invalid JSON in config: {e}", file=sys.stderr)
        sys.exit(1)

    projector = Projector(config)
    final_output, projection_errors = projector.project_all(canonical_candidates)

    if projection_errors:
        for err in projection_errors:
            print(f"[Pipeline] Projection error: {err}", file=sys.stderr)

    print(f"[Pipeline]   → Projected {len(final_output)} records", file=sys.stderr)

    # -----------------------------------------
    # 4. Validation Layer
    # -----------------------------------------
    print("[Pipeline] Validating output schema...", file=sys.stderr)
    validator = SchemaValidator(config)
    valid_count, invalid_count, error_details = validator.validate_batch(final_output)

    if error_details:
        for detail in error_details:
            for err in detail["errors"]:
                print(f"[Pipeline] Validation: {err} (record #{detail['record_index']})", file=sys.stderr)

    print(f"[Pipeline]   → Valid: {valid_count}, Invalid: {invalid_count}", file=sys.stderr)

    # -----------------------------------------
    # 5. Output
    # -----------------------------------------
    output_json = json.dumps(final_output, indent=2)

    if args.output:
        os.makedirs(os.path.dirname(args.output) or ".", exist_ok=True)
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(output_json)
        print(f"[Pipeline] Output written to: {args.output}", file=sys.stderr)
    else:
        print(output_json)

    print("[Pipeline] Done.", file=sys.stderr)


if __name__ == "__main__":
    main()