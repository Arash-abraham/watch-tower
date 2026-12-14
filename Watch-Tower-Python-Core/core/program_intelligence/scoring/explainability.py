"""Render a human-readable, evidence-linked explanation of a score."""

from __future__ import annotations


def render_explanation(result: dict) -> str:
    lines = [
        f"Research priority {result['total']:.0f}/100 ({result['category']}), "
        f"confidence {result['confidence']:.0%}.",
    ]
    gate = result.get("gate") or {}
    if gate.get("status") != "ELIGIBLE":
        lines.append(f"Scope authorization gate: {gate.get('status')} — {gate.get('reason')}")
        lines.append("Authorization is enforced independently of scoring; an ineligible asset cannot be prioritized.")
        return "\n".join(lines)
    lines.append("Factor breakdown (points / weight):")
    for factor in result.get("factors", []):
        missing = " [missing data]" if factor.get("missing") else (" [stale data]" if factor.get("stale") else "")
        lines.append(f"- {factor['factor']}: {factor['points']:.1f}/{factor['weight']} — {factor.get('detail', '')}{missing}")
    if result.get("increased"):
        lines.append("Increased by: " + "; ".join(result["increased"]))
    if result.get("decreased"):
        lines.append("Reduced by: " + "; ".join(result["decreased"]))
    if result.get("missing_info"):
        lines.append("Missing intelligence: " + ", ".join(result["missing_info"]))
    lines.append("Research priority is NOT a vulnerability probability. "
                 "Evidence of a vulnerability still requires validation.")
    return "\n".join(lines)
