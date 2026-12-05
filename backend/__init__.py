"""Titian backend — Checkpoint 1 SOS intake slice.

Python 3.12 package owned by Person A. Reads a pending pasted SOS report,
extracts structured fields behind a swappable extractor, validates against the
shared ``cases/`` contract, and writes exactly one case linked atomically back
to its source report.

All source is confined to this ``backend/`` package (except the root
``.gitignore``).
"""
