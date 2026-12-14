"""Module 04 — Smart Change Detection & Risk Prioritization Engine.

Ingests events from the Asset (01), Scope (02) and Technology (03)
intelligence modules plus legacy platform changes, normalizes them into
one canonical event model, deduplicates and noise-filters them,
correlates related events into intelligence incidents, and scores every
incident with an explainable, versioned, reproducible priority model.

A priority score ranks *investigation effort*. It never claims a
vulnerability exists and never grants authorization.
"""
