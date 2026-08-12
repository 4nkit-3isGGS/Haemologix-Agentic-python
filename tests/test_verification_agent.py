"""Unit tests for verification_agent node and check_donor_eligibility rules."""
from __future__ import annotations

import datetime as dt

import pytest

from haemologix_agentic.agents.verification_agent import check_donor_eligibility, verification_agent_node
from haemologix_agentic.db.models import Donor, DonorProfile


class DummyDonor:
    def __init__(
        self,
        id="d1",
        dateOfBirth=dt.datetime(1995, 5, 15),
        weight="70",
        bmi="22.5",
        bloodGroup="O+",
        gender="male",
        hasDonatedBefore=False,
        lastDonationDate=None,
        status="APPROVED",
        isAvailable=True,
    ):
        self.id = id
        self.dateOfBirth = dateOfBirth
        self.weight = weight
        self.bmi = bmi
        self.bloodGroup = bloodGroup
        self.gender = gender
        self.hasDonatedBefore = hasDonatedBefore
        self.lastDonationDate = lastDonationDate
        self.status = status
        self.isAvailable = isAvailable


class DummyProfile:
    def __init__(
        self,
        hemoglobin="14.5",
        hivTest="NEGATIVE",
        hepatitisBTest="NEGATIVE",
        hepatitisCTest="NEGATIVE",
        syphilisTest="NEGATIVE",
        malariaTest="NEGATIVE",
    ):
        self.hemoglobin = hemoglobin
        self.hivTest = hivTest
        self.hepatitisBTest = hepatitisBTest
        self.hepatitisCTest = hepatitisCTest
        self.syphilisTest = syphilisTest
        self.malariaTest = malariaTest


def test_check_donor_eligibility_passed():
    donor = DummyDonor()
    profile = DummyProfile()
    res = check_donor_eligibility(donor, profile)
    assert res["passed"] is True
    assert len(res["failed_criteria"]) == 0


def test_check_donor_eligibility_fails_low_hemoglobin():
    donor = DummyDonor()
    profile = DummyProfile(hemoglobin="11.0")
    res = check_donor_eligibility(donor, profile)
    assert res["passed"] is False
    assert any(c["criterion"] == "Hemoglobin" for c in res["failed_criteria"])


def test_check_donor_eligibility_fails_positive_disease_test():
    donor = DummyDonor()
    profile = DummyProfile(hivTest="POSITIVE")
    res = check_donor_eligibility(donor, profile)
    assert res["passed"] is False
    assert any(c["criterion"] == "HIV Test" for c in res["failed_criteria"])


def test_check_donor_eligibility_fails_underweight():
    donor = DummyDonor(weight="42")
    profile = DummyProfile()
    res = check_donor_eligibility(donor, profile)
    assert res["passed"] is False
    assert any(c["criterion"] == "Weight" for c in res["failed_criteria"])


@pytest.fixture()
def seeded():
    from scripts.cleanup_demo_data import cleanup
    from scripts.seed_demo_data import seed

    ids = seed()
    yield ids
    cleanup()


def test_verification_agent_node_execution(seeded):
    state = {
        "alert_id": seeded["alert_id"],
        "blood_type": "O+",
        "units_needed": 2,
        "search_radius_km": 50.0,
        "log": [],
    }
    result = verification_agent_node(state)
    assert "verified_donor_ids" in result
    assert isinstance(result["verified_donor_ids"], list)
    assert len(result["log"]) > 0
    assert "verification_agent" in result["log"][0]
