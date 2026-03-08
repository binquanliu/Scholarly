#!/usr/bin/env python3
"""
Search OpenAlex API for academic articles related to AI/algorithmic recruitment
across 14 top-tier journals. Exports results to CSV.

Usage:
    python openalex_search.py
    python openalex_search.py --email your@email.com   # faster (polite pool)
"""

import argparse
import csv
import time

import requests

# 14 target journals with their print ISSNs
JOURNALS = {
    "Journal of Applied Psychology": "0021-9010",
    "Academy of Management Journal": "0001-4273",
    "Personnel Psychology": "0031-5826",
    "Journal of Management": "0149-2063",
    "Organizational Behavior and Human Decision Processes": "0749-5978",
    "Organization Science": "1047-7039",
    "Administrative Science Quarterly": "0001-8392",
    "Journal of Personality and Social Psychology": "0022-3514",
    "Psychological Bulletin": "0033-2909",
    "Journal of Vocational Behavior": "0001-8791",
    "Organizational Research Methods": "1094-4281",
    "Applied Psychological Measurement": "0146-6216",
    "Journal of Business and Psychology": "0889-3268",
    "Journal of Occupational Health Psychology": "1076-8998",
}

# Keyword groups: each is (group_label, [sub_queries])
# OpenAlex search doesn't support Boolean OR/AND operators,
# so we split OR-based groups into separate sub-queries.
# Multiple words without quotes are implicitly ANDed by OpenAlex.
KEYWORD_GROUPS = [
    (
        '"algorithmic hiring" OR "AI hiring" OR "AI recruitment"',
        ['"algorithmic hiring"', '"AI hiring"', '"AI recruitment"'],
    ),
    (
        '"E-recruitment"',
        ['"E-recruitment"'],
    ),
    (
        '"people analytics" OR "HR analytics"',
        ['"people analytics"', '"HR analytics"'],
    ),
    (
        '"talent search" OR "candidate sourcing"',
        ['"talent search"', '"candidate sourcing"'],
    ),
    (
        '"semantic search" AND recruitment',
        ['"semantic search" recruitment'],
    ),
    (
        '"programmatic job advertising"',
        ['"programmatic job advertising"'],
    ),
    (
        '"job recommendation system" OR "job recommendation"',
        ['"job recommendation system"', '"job recommendation"'],
    ),
    (
        '"job search behavior" AND (AI OR algorithm)',
        ['"job search behavior" AI', '"job search behavior" algorithm'],
    ),
    (
        '"person-job fit" AND (AI OR algorithm OR model)',
        ['"person-job fit" AI', '"person-job fit" algorithm', '"person-job fit" model'],
    ),
    (
        '"recruitment recommender system" OR "talent recommendation"',
        ['"recruitment recommender system"', '"talent recommendation"'],
    ),
    (
        '"reciprocal recommendation" AND recruitment',
        ['"reciprocal recommendation" recruitment'],
    ),
    (
        '"two-sided matching" AND recruitment',
        ['"two-sided matching" recruitment'],
    ),
]

BASE_URL = "https://api.openalex.org/works"
OUTPUT_FILE = "openalex_results.csv"
CSV_FIELDS = [
    "title",
    "authors",
    "journal",
    "year",
    "cited_by_count",
    "doi",
    "openalex_id",
    "abstract",
    "matched_keywords",
]


def reconstruct_abstract(inverted_index):
    """Reconstruct abstract text from OpenAlex inverted index format."""
    if not inverted_index:
        return ""
    word_positions = []
    for word, positions in inverted_index.items():
        for pos in positions:
            word_positions.append((pos, word))
    word_positions.sort()
    return " ".join(word for _, word in word_positions)


def parse_work(work):
    """Parse an OpenAlex work object into a flat dict."""
    authors = "; ".join(
        a.get("author", {}).get("display_name", "")
        for a in work.get("authorships", [])
    )
    abstract = reconstruct_abstract(work.get("abstract_inverted_index"))
    source = (work.get("primary_location") or {}).get("source") or {}
    return {
        "title": work.get("title", ""),
        "authors": authors,
        "journal": source.get("display_name", ""),
        "year": work.get("publication_year", ""),
        "cited_by_count": work.get("cited_by_count", 0),
        "doi": work.get("doi", ""),
        "openalex_id": work.get("id", ""),
        "abstract": abstract,
    }


def search_openalex(query, issn, email=None):
    """Search OpenAlex for works matching query in a specific journal."""
    params = {
        "search": query,
        "filter": f"primary_location.source.issn:{issn}",
        "per_page": 200,
        "cursor": "*",
    }
    if email:
        params["mailto"] = email

    results = []
    while True:
        try:
            resp = requests.get(BASE_URL, params=params, timeout=30)
            resp.raise_for_status()
        except requests.RequestException as e:
            print(f"  [WARNING] Request failed: {e}")
            break

        data = resp.json()
        works = data.get("results", [])
        if not works:
            break

        for work in works:
            results.append(parse_work(work))

        next_cursor = data.get("meta", {}).get("next_cursor")
        if not next_cursor:
            break
        params["cursor"] = next_cursor
        time.sleep(0.3)

    return results


def main():
    parser = argparse.ArgumentParser(
        description="Search OpenAlex for AI recruitment literature"
    )
    parser.add_argument(
        "--email",
        help="Your email for OpenAlex polite pool (faster rate limits)",
        default=None,
    )
    parser.add_argument(
        "--output", "-o",
        help=f"Output CSV file (default: {OUTPUT_FILE})",
        default=OUTPUT_FILE,
    )
    args = parser.parse_args()

    # Count total API calls for progress tracking
    total_calls = sum(len(subs) for _, subs in KEYWORD_GROUPS) * len(JOURNALS)
    call_num = 0

    # Collect all results, keyed by openalex_id for deduplication
    all_results = {}  # openalex_id -> {record + matched_keywords set}

    for group_label, sub_queries in KEYWORD_GROUPS:
        print(f"\n=== Keyword group: {group_label} ===")
        for query in sub_queries:
            for journal_name, issn in JOURNALS.items():
                call_num += 1
                print(
                    f"[{call_num}/{total_calls}] "
                    f"Searching '{query}' in {journal_name}"
                )
                works = search_openalex(query, issn, email=args.email)
                print(f"  Found {len(works)} result(s)")

                for work in works:
                    oa_id = work["openalex_id"]
                    if oa_id in all_results:
                        all_results[oa_id]["matched_keywords"].add(group_label)
                    else:
                        work["matched_keywords"] = {group_label}
                        all_results[oa_id] = work

                time.sleep(0.5)

    # Write CSV
    print(f"\nTotal unique articles: {len(all_results)}")
    print(f"Writing to {args.output}...")

    with open(args.output, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for record in sorted(
            all_results.values(),
            key=lambda x: x.get("cited_by_count", 0),
            reverse=True,
        ):
            record["matched_keywords"] = " | ".join(
                sorted(record["matched_keywords"])
            )
            writer.writerow(record)

    print("Done!")


if __name__ == "__main__":
    main()
