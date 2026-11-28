# Founding Engineer Take-Home Assessment (Monorepo)

This repository contains the deliverables for the Founding Engineer take-home assessment.

## Repository Modules

- **[Part 1: Zepto Internal API Production Search Crawler](part1/README.md)**:
  - Zero-browser internal backend API crawler for Zepto quick-commerce across 3 Bengaluru localities and 10 keywords.
  - Coordinate-to-Dark-Store resolution (`lat/lng` → `store_id`).
  - Production resilience (TLS fingerprinting with `curl_cffi`, polite rate limits with jitter, exponential backoff retries, atomic resumable checkpointing).
  - Clean CSV dataset export (`part1/zepto_search_results.csv`), unit tests (`pytest`), validation script (`validate_csv.py`), and technical writeup (`part1/writeup.md`).

For full execution instructions, architecture details, and verification commands, see **[part1/README.md](part1/README.md)**.
