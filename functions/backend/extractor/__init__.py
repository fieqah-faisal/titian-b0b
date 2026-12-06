"""Extractor package: the ``extract(text) -> dict`` interface and its
implementations.

- ``base``        — the ``Extractor`` protocol (Task 4.1)
- ``fake``        — credential-free, deterministic ``Fake_Extractor`` (Task 4.2)
- ``real_gemini`` — ``Real_Extractor`` via ``google-genai`` structured output (Task 14.1)

Both implementations return the same dict shape and are routed through the
identical validator. Neither sets ``location`` — coordinates are never derived
from text.
"""
