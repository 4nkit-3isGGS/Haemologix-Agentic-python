"""Verification agent: performs autonomous donor screening, eligibility checks, and safety overrides.

Python port of verificationAgent.ts for LangGraph.
"""
from __future__ import annotations

import datetime as dt
import logging
from typing import Any, TypedDict

from sqlalchemy import select

from haemologix_agentic.agents.db_utils import log_decision, publish_event
from haemologix_agentic.agents.state import GraphState
from haemologix_agentic.db.models import Donor, DonorProfile
from haemologix_agentic.db.session import get_session
from haemologix_agentic.domain.compatibility import compatible_donors
from haemologix_agentic.llm.client import call_llm_json

logger = logging.getLogger(__name__)


class EligibilityCriterion(TypedDict):
    criterion: str
    value: Any
    required: str
    reason: str
    passed: bool


class EligibilityCheckResult(TypedDict):
    passed: bool
    failed_criteria: list[EligibilityCriterion]
    all_criteria: list[EligibilityCriterion]


def check_donor_eligibility(donor: Donor, profile: DonorProfile | None) -> EligibilityCheckResult:
    """Screens a donor against medical criteria (ported from TS checkDonorEligibility)."""
    failed_criteria: list[EligibilityCriterion] = []
    all_criteria: list[EligibilityCriterion] = []
    today = dt.datetime.utcnow().date()

    # 1. Age Check (18-65 years)
    dob = donor.dateOfBirth.date() if isinstance(donor.dateOfBirth, dt.datetime) else donor.dateOfBirth
    age = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
    age_passed = 18 <= age <= 65
    age_check: EligibilityCriterion = {
        "criterion": "Age",
        "value": age,
        "required": "18-65 years",
        "reason": "You must be at least 18 years old to donate blood" if age < 18 else ("Maximum donor age is 65 years" if age > 65 else "Age requirement met"),
        "passed": age_passed,
    }
    all_criteria.append(age_check)
    if not age_passed:
        failed_criteria.append(age_check)

    # 2. Weight Check (minimum 50kg)
    try:
        weight = float(donor.weight)
    except (ValueError, TypeError):
        weight = 0.0
    weight_passed = weight >= 50.0
    weight_check: EligibilityCriterion = {
        "criterion": "Weight",
        "value": f"{weight} kg",
        "required": "Minimum 50 kg",
        "reason": "Minimum weight requirement is 50kg to safely donate blood",
        "passed": weight_passed,
    }
    all_criteria.append(weight_check)
    if not weight_passed:
        failed_criteria.append(weight_check)

    # 3. BMI Check (minimum 18.5)
    try:
        bmi = float(donor.bmi)
    except (ValueError, TypeError):
        bmi = 0.0
    bmi_passed = bmi >= 18.5
    bmi_check: EligibilityCriterion = {
        "criterion": "BMI",
        "value": f"{bmi:.1f}",
        "required": "Minimum 18.5",
        "reason": "BMI must be at least 18.5 (underweight individuals not eligible)",
        "passed": bmi_passed,
    }
    all_criteria.append(bmi_check)
    if not bmi_passed:
        failed_criteria.append(bmi_check)

    # 4. Hemoglobin Check (minimum 12.5 g/dL)
    try:
        hemoglobin = float(profile.hemoglobin) if profile and profile.hemoglobin is not None else None
    except (ValueError, TypeError):
        hemoglobin = None

    hb_passed = hemoglobin is not None and hemoglobin >= 12.5
    hb_check: EligibilityCriterion = {
        "criterion": "Hemoglobin",
        "value": f"{hemoglobin} g/dL" if hemoglobin is not None else "Not provided",
        "required": "Minimum 12.5 g/dL",
        "reason": "Hemoglobin level must be at least 12.5 g/dL to donate blood safely",
        "passed": hb_passed,
    }
    all_criteria.append(hb_check)
    if not hb_passed:
        failed_criteria.append(hb_check)

    # 5. Disease Tests Check (all must be negative)
    disease_tests = [
        ("HIV", profile.hivTest if profile else None),
        ("Hepatitis B", profile.hepatitisBTest if profile else None),
        ("Hepatitis C", profile.hepatitisCTest if profile else None),
        ("Syphilis", profile.syphilisTest if profile else None),
        ("Malaria", profile.malariaTest if profile else None),
    ]

    for name, val in disease_tests:
        is_negative = bool(val and str(val).strip().upper() == "NEGATIVE")
        test_check: EligibilityCriterion = {
            "criterion": f"{name} Test",
            "value": str(val) if val is not None else "Not provided",
            "required": "Negative",
            "reason": f"{name} test must be negative for blood donation eligibility",
            "passed": is_negative,
        }
        all_criteria.append(test_check)
        if not is_negative:
            failed_criteria.append(test_check)

    # 6. Donation Interval Check (if not first-time donor)
    if donor.hasDonatedBefore and donor.lastDonationDate:
        last_donation = donor.lastDonationDate.date() if isinstance(donor.lastDonationDate, dt.datetime) else donor.lastDonationDate
        days_diff = (today - last_donation).days
        months_diff = days_diff / 30.0
        required_gap_months = 3 if str(donor.gender).lower() == "male" else 4
        interval_passed = months_diff >= required_gap_months

        interval_check: EligibilityCriterion = {
            "criterion": "Donation Interval",
            "value": f"{months_diff:.1f} months since last donation",
            "required": f"Minimum {required_gap_months} months",
            "reason": f"You must wait at least {required_gap_months} months since your last donation ({'male' if required_gap_months == 3 else 'female'} donor)",
            "passed": interval_passed,
        }
        all_criteria.append(interval_check)
        if not interval_passed:
            failed_criteria.append(interval_check)

    return {
        "passed": len(failed_criteria) == 0,
        "failed_criteria": failed_criteria,
        "all_criteria": all_criteria,
    }


def _reason_about_eligibility(
    eligibility_result: EligibilityCheckResult,
    donor: Donor,
    profile: DonorProfile | None,
) -> dict | None:
    """Uses LLM reasoning for eligibility screening decisions (ported from TS reasonAboutEligibility)."""
    system = (
        "You are an autonomous medical verification agent screening blood donors. "
        "Analyze the donor eligibility check results and return a single JSON object only, "
        "with keys: final_decision ('approved', 'rejected', or 'needs_review'), reasoning (string), "
        "confidence (0.0 to 1.0 float), edge_cases (list of strings), recommendations (list of strings)."
    )
    user = (
        f"Donor ID: {donor.id}\n"
        f"Blood Group: {donor.bloodGroup}\n"
        f"Passed Rule Check: {eligibility_result['passed']}\n"
        f"Failed Criteria: {eligibility_result['failed_criteria']}\n"
        f"All Criteria: {eligibility_result['all_criteria']}\n"
    )
    res = call_llm_json(system, user)
    if not res.used_llm or res.parsed is None:
        return None
    parsed = res.parsed
    if parsed.get("final_decision") not in ("approved", "rejected", "needs_review"):
        return None
    return parsed


def verification_agent_node(state: GraphState) -> dict:
    """Graph node performing autonomous donor verification and eligibility screening."""
    blood_type = state.get("blood_type", "O+")
    compatible_types = compatible_donors(blood_type)
    alert_id = state.get("alert_id", "")

    verified_ids: list[str] = []
    rejected_count = 0

    with get_session() as session:
        stmt = select(Donor, DonorProfile).outerjoin(
            DonorProfile, DonorProfile.donorId == Donor.id
        ).where(
            Donor.status == "APPROVED",
            Donor.bloodGroup.in_(compatible_types),
            Donor.isAvailable.is_(True),
        )
        rows = session.execute(stmt).all()

        for donor, profile in rows:
            result = check_donor_eligibility(donor, profile)

            # LLM reasoning or algorithmic fallback
            llm_res = _reason_about_eligibility(result, donor, profile)
            if llm_res is not None:
                final_decision = llm_res["final_decision"]
                reasoning = llm_res.get("reasoning", "")
                confidence = float(llm_res.get("confidence", 1.0))
                used_llm = True
            else:
                final_decision = "approved" if result["passed"] else "rejected"
                reasoning = "All eligibility criteria met. Donor approved." if result["passed"] else f"Failed {len(result['failed_criteria'])} criteria"
                confidence = 1.0
                used_llm = False

            # Hard safety override: if critical medical criteria failed, force rejection
            critical_failures = [
                c for c in result["failed_criteria"]
                if c["criterion"] in ("Age", "Weight", "Hemoglobin") or "Test" in c["criterion"]
            ]
            if critical_failures and final_decision == "approved":
                logger.warning(
                    "LLM suggested approval for donor %s but critical criteria failed. Safety override applied.",
                    donor.id,
                )
                final_decision = "rejected"
                reasoning = f"Critical medical requirements failed: {[c['criterion'] for c in critical_failures]}. Safety override applied."

            if final_decision == "approved" and result["passed"]:
                verified_ids.append(donor.id)
                publish_event(
                    session,
                    "verification.eligibility.passed.v1",
                    {"donor_id": donor.id, "alert_id": alert_id},
                    "verification_agent",
                )
                event_type = "eligibility_passed"
            else:
                rejected_count += 1
                publish_event(
                    session,
                    "verification.eligibility.failed.v1",
                    {"donor_id": donor.id, "alert_id": alert_id, "failed_criteria": result["failed_criteria"]},
                    "verification_agent",
                )
                event_type = "eligibility_failed"

            log_decision(
                session,
                agent_type="verification_agent",
                event_type=event_type,
                request_id=alert_id or donor.id,
                decision={
                    "donor_id": donor.id,
                    "passed": result["passed"],
                    "final_decision": final_decision,
                    "reasoning": reasoning,
                    "failed_criteria": result["failed_criteria"],
                    "used_llm": used_llm,
                },
                confidence=confidence,
            )

    return {
        "verified_donor_ids": verified_ids,
        "log": [f"verification_agent: verified={len(verified_ids)} rejected={rejected_count}"],
    }
