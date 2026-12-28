"""Illustrate a model-facing result without sending data to an AI service."""

import json

from lab import load_cases, run_case


def evidence(result):
    """Only the fully evaluated checked result reaches this interface."""
    packet = {
        "question": "Which parcels missed their handover deadline?",
        "scope": "Closed dispatch batch B17, 15 June 2026",
        "status": result["status"],
    }
    if result["status"] == "REFUSED":
        return {
            **packet,
            "answer": None,
            "reason": "Incomplete or inconsistent evidence",
            "diagnostics": result["issues"],
        }
    if result["status"] == "ERROR":
        return {**packet, "answer": None, "reason": "Report unavailable"}
    if result["status"] not in ("ROWS", "EMPTY"):
        raise ValueError("Unrecognised report status")
    if result["count"] != len(result["rows"]):
        raise ValueError("A preview cannot support the complete-list request")
    if (result["status"] == "EMPTY") != (result["count"] == 0):
        raise ValueError("Inconsistent report status")
    return {**packet, "answer": {"late_parcel_ids": [row[0] for row in result["rows"]]}}


if __name__ == "__main__":
    cases = load_cases()
    for key in ["D01", "D02", "D03", "D05", "D17"]:
        _, checked = run_case(cases[key])
        print(json.dumps({"case": key, "evidence": evidence(checked)}, ensure_ascii=False))
