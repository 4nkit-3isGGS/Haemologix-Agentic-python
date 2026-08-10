"""Creates a small, clearly-marked set of demo hospitals, donors and one alert.

All generated rows are identifiable two ways: names are prefixed "DEMO_" and donor
emails use the @demo.haemologix.test domain (see config.settings). Safe to run
repeatedly, it always creates fresh rows with new ids; run cleanup_demo_data.py to
remove everything it created.
"""
from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from haemologix_agentic.agents.db_utils import new_id
from haemologix_agentic.config import settings
from haemologix_agentic.db.models import Alert, Donor, DonorProfile, HospitalRegistration, InventoryUnit
from haemologix_agentic.db.session import get_session

# Bengaluru-area coordinates so distances are realistic and within typical search radii.
REQUESTING_HOSPITAL_LAT = 12.9716
REQUESTING_HOSPITAL_LON = 77.5946

DONOR_OFFSETS_KM = [1, 5, 12, 18, 25, 40]  # roughly translates to degrees below


def _offset_coord(base: float, km: float) -> float:
    return base + km / 111.0


def seed() -> dict[str, str]:
    now = dt.datetime.utcnow()
    with get_session() as session:
        requesting_hospital = HospitalRegistration(
            id=new_id(),
            bloodBankLicense="DEMO-LICENSE-001",
            sbtcNoc=True,
            nocNumber="DEMO-NOC-001",
            nbtcCompliance=True,
            nacoCompliance=True,
            hospitalName=f"{settings.demo_name_prefix}City General Hospital",
            hospitalAddress="1 Demo Street",
            city="Bengaluru",
            state="Karnataka",
            pincode="560001",
            operationalStatus="ACTIVE",
            coldStorageFacility=True,
            temperatureStandards=True,
            testingLabsOnsite=True,
            affiliatedLabs="none",
            qualifiedMedicalOfficer=True,
            certifiedTechnicians="2",
            contactEmail=f"requesting@{settings.demo_email_domain}",
            contactPhone="9999900001",
            inventoryReporting=True,
            realTimeUpdates=True,
            emergencyResponseCommitment=True,
            responseTimeMinutes="30",
            dataHandlingCommitment=True,
            confidentialityAgreement=True,
            contactDetails24x7="9999900001",
            mouAcceptance=True,
            repName=f"{settings.demo_name_prefix}Rep One",
            repDesignation="Administrator",
            repIdNumber="DEMO-ID-1",
            repEmail=f"rep1@{settings.demo_email_domain}",
            repPhone="9999900001",
            termsAccepted=True,
            dataProcessingConsent=True,
            networkParticipationAgreement=True,
            status="APPROVED",
            latitude=str(REQUESTING_HOSPITAL_LAT),
            longitude=str(REQUESTING_HOSPITAL_LON),
        )
        session.add(requesting_hospital)

        network_hospital = HospitalRegistration(
            id=new_id(),
            bloodBankLicense="DEMO-LICENSE-002",
            sbtcNoc=True,
            nocNumber="DEMO-NOC-002",
            nbtcCompliance=True,
            nacoCompliance=True,
            hospitalName=f"{settings.demo_name_prefix}Regional Blood Bank",
            hospitalAddress="2 Demo Street",
            city="Bengaluru",
            state="Karnataka",
            pincode="560002",
            operationalStatus="ACTIVE",
            coldStorageFacility=True,
            temperatureStandards=True,
            testingLabsOnsite=True,
            affiliatedLabs="none",
            qualifiedMedicalOfficer=True,
            certifiedTechnicians="3",
            contactEmail=f"network@{settings.demo_email_domain}",
            contactPhone="9999900002",
            inventoryReporting=True,
            realTimeUpdates=True,
            emergencyResponseCommitment=True,
            responseTimeMinutes="20",
            dataHandlingCommitment=True,
            confidentialityAgreement=True,
            contactDetails24x7="9999900002",
            mouAcceptance=True,
            repName=f"{settings.demo_name_prefix}Rep Two",
            repDesignation="Administrator",
            repIdNumber="DEMO-ID-2",
            repEmail=f"rep2@{settings.demo_email_domain}",
            repPhone="9999900002",
            termsAccepted=True,
            dataProcessingConsent=True,
            networkParticipationAgreement=True,
            status="APPROVED",
            latitude=str(_offset_coord(REQUESTING_HOSPITAL_LAT, 15)),
            longitude=str(_offset_coord(REQUESTING_HOSPITAL_LON, 15)),
        )
        session.add(network_hospital)
        session.flush()

        donor_blood_groups = ["O-", "O+", "A+", "B+", "AB+", "O+"]
        donor_ids = []
        for i, (offset_km, blood_group) in enumerate(zip(DONOR_OFFSETS_KM, donor_blood_groups)):
            donor = Donor(
                id=new_id(),
                name=f"{settings.demo_name_prefix}Donor{i} Test",
                email=f"donor{i}@{settings.demo_email_domain}",
                phone=f"88888800{i:02d}",
                dateOfBirth=now.replace(year=now.year - 28),
                gender="male" if i % 2 == 0 else "female",
                address="Demo Address",
                city="Bengaluru",
                state="Karnataka",
                pincode="560001",
                weight="65",
                height="170",
                bmi="22.5",
                lastDonationDate=now - dt.timedelta(days=150),
                hasDonatedBefore=True,
                bloodGroup=blood_group,
                status="APPROVED",
                latitude=str(_offset_coord(REQUESTING_HOSPITAL_LAT, offset_km)),
                longitude=str(_offset_coord(REQUESTING_HOSPITAL_LON, offset_km)),
                isAvailable=True,
            )
            session.add(donor)
            session.flush()
            profile = DonorProfile(
                id=new_id(),
                donorId=donor.id,
                emergencyContact="Demo Contact",
                emergencyPhone="7777700000",
                donationCount="3",
                recentVaccinations=False,
                hivTest="NEGATIVE",
                hepatitisBTest="NEGATIVE",
                hepatitisCTest="NEGATIVE",
                syphilisTest="NEGATIVE",
                malariaTest="NEGATIVE",
                hemoglobin="14.2",
                plateletCount="250000",
                wbcCount="6000",
                dataProcessingConsent=True,
                medicalScreeningConsent=True,
                termsAccepted=True,
            )
            session.add(profile)
            donor_ids.append(donor.id)

        inventory_unit = InventoryUnit(
            id=new_id(),
            hospitalId=network_hospital.id,
            bloodType="O+",
            units=6,
            expiryDate=now + dt.timedelta(days=20),
            reserved=False,
        )
        session.add(inventory_unit)

        alert = Alert(
            id=new_id(),
            bloodType="O+",
            latitude=str(REQUESTING_HOSPITAL_LAT),
            longitude=str(REQUESTING_HOSPITAL_LON),
            urgency="HIGH",
            unitsNeeded="3",
            searchRadius="50",
            description=f"{settings.demo_name_prefix}seed alert",
            hospitalId=requesting_hospital.id,
            autoDetected=True,
            status="PENDING",
        )
        session.add(alert)
        session.flush()

        ids = {
            "requesting_hospital_id": requesting_hospital.id,
            "network_hospital_id": network_hospital.id,
            "inventory_unit_id": inventory_unit.id,
            "alert_id": alert.id,
            "donor_ids": donor_ids,
        }
    return ids


if __name__ == "__main__":
    result = seed()
    print("Seeded demo data:")
    for key, value in result.items():
        print(f"  {key}: {value}")
