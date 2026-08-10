"""SQLAlchemy ORM models mapped onto the existing Prisma-managed Postgres tables.

Column names mirror the exact camelCase names already in the staging database
(verified with an information_schema query, not guessed). Only the columns this
project reads or writes are declared; other columns that exist in the real
tables are simply not modeled here.
"""
from __future__ import annotations

import datetime as dt

from sqlalchemy import Boolean, Column, DateTime, Double, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, relationship


class Base(DeclarativeBase):
    pass


class Donor(Base):
    """The onboarding record. Split from the old single `DonorRegistration` table:
    everything asked at signup lives here, everything asked later lives on `profile`.
    """

    __tablename__ = "Donor"

    id = Column(Text, primary_key=True)
    name = Column(Text, nullable=False)
    phone = Column(Text, nullable=False)
    email = Column(Text, nullable=False)
    address = Column(Text, nullable=False)
    city = Column(Text, nullable=False)
    state = Column(Text, nullable=False)
    pincode = Column(Text, nullable=False)
    dateOfBirth = Column(DateTime, nullable=False)
    weight = Column(Text, nullable=False)
    height = Column(Text, nullable=False)
    bmi = Column(Text, nullable=False)
    hasDonatedBefore = Column(Boolean, nullable=False, default=False)
    lastDonationDate = Column(DateTime, nullable=True)
    diseases = Column(Text, nullable=True)
    clerkUserId = Column(Text, nullable=True)
    password = Column(Text, nullable=True)
    status = Column(String(8), nullable=False, default="PENDING")
    createdAt = Column(DateTime, nullable=False, default=dt.datetime.utcnow)
    updatedAt = Column(DateTime, nullable=False, default=dt.datetime.utcnow)
    bloodGroup = Column(Text, nullable=False)
    gender = Column(Text, nullable=False)
    isAvailable = Column(Boolean, nullable=False, default=True)
    latitude = Column(Text, nullable=True)
    longitude = Column(Text, nullable=True)
    verificationAttempts = Column(Integer, nullable=False, default=0)
    suspendedUntil = Column(DateTime, nullable=True)
    lastVerificationAt = Column(DateTime, nullable=True)

    profile = relationship("DonorProfile", back_populates="donor", uselist=False)


class DonorProfile(Base):
    """Detail gathered after onboarding, a section at a time. Every column is
    nullable by design; absence means "not yet screened", never "passed".
    """

    __tablename__ = "DonorProfile"

    id = Column(Text, primary_key=True)
    donorId = Column(Text, ForeignKey("Donor.id"), nullable=False, unique=True)

    emergencyContact = Column(Text, nullable=True)
    emergencyPhone = Column(Text, nullable=True)
    medications = Column(Text, nullable=True)
    recentVaccinations = Column(Boolean, nullable=True)
    vaccinationDetails = Column(Text, nullable=True)
    donationCount = Column(Text, nullable=True)

    hivTest = Column(Text, nullable=True)
    hepatitisBTest = Column(Text, nullable=True)
    hepatitisCTest = Column(Text, nullable=True)
    syphilisTest = Column(Text, nullable=True)
    malariaTest = Column(Text, nullable=True)

    hemoglobin = Column(Text, nullable=True)
    plateletCount = Column(Text, nullable=True)
    wbcCount = Column(Text, nullable=True)

    bloodTestReport = Column(Text, nullable=True)
    idProof = Column(Text, nullable=True)
    medicalCertificate = Column(Text, nullable=True)

    dataProcessingConsent = Column(Boolean, nullable=False, default=False)
    medicalScreeningConsent = Column(Boolean, nullable=False, default=False)
    termsAccepted = Column(Boolean, nullable=False, default=False)

    createdAt = Column(DateTime, nullable=False, default=dt.datetime.utcnow)
    updatedAt = Column(DateTime, nullable=False, default=dt.datetime.utcnow)

    donor = relationship("Donor", back_populates="profile")


class HospitalRegistration(Base):
    __tablename__ = "HospitalRegistration"

    id = Column(Text, primary_key=True)
    bloodBankLicense = Column(Text, nullable=False)
    licenseExpiryDate = Column(DateTime, nullable=True)
    sbtcNoc = Column(Boolean, nullable=False)
    nocNumber = Column(Text, nullable=False)
    nocExpiryDate = Column(DateTime, nullable=True)
    nbtcCompliance = Column(Boolean, nullable=False)
    nacoCompliance = Column(Boolean, nullable=False)
    hospitalName = Column(Text, nullable=False)
    hospitalAddress = Column(Text, nullable=False)
    city = Column(Text, nullable=False)
    state = Column(Text, nullable=False)
    pincode = Column(Text, nullable=False)
    operationalStatus = Column(Text, nullable=False)
    coldStorageFacility = Column(Boolean, nullable=False)
    temperatureStandards = Column(Boolean, nullable=False)
    testingLabsOnsite = Column(Boolean, nullable=False)
    affiliatedLabs = Column(Text, nullable=False)
    qualifiedMedicalOfficer = Column(Boolean, nullable=False)
    certifiedTechnicians = Column(Text, nullable=False)
    contactEmail = Column(Text, nullable=False)
    contactPhone = Column(Text, nullable=False)
    inventoryReporting = Column(Boolean, nullable=False)
    realTimeUpdates = Column(Boolean, nullable=False)
    emergencyResponseCommitment = Column(Boolean, nullable=False)
    responseTimeMinutes = Column(Text, nullable=False)
    dataHandlingCommitment = Column(Boolean, nullable=False)
    confidentialityAgreement = Column(Boolean, nullable=False)
    bloodBankLicenseDoc = Column(Text, nullable=True)
    hospitalRegistrationCert = Column(Text, nullable=True)
    authorizedRepIdProof = Column(Text, nullable=True)
    contactDetails24x7 = Column(Text, nullable=False)
    mouAcceptance = Column(Boolean, nullable=False)
    repName = Column(Text, nullable=False)
    repDesignation = Column(Text, nullable=False)
    repIdNumber = Column(Text, nullable=False)
    repEmail = Column(Text, nullable=False)
    repPhone = Column(Text, nullable=False)
    termsAccepted = Column(Boolean, nullable=False)
    dataProcessingConsent = Column(Boolean, nullable=False)
    networkParticipationAgreement = Column(Boolean, nullable=False)
    status = Column(String(8), nullable=False, default="PENDING")
    createdAt = Column(DateTime, nullable=False, default=dt.datetime.utcnow)
    updatedAt = Column(DateTime, nullable=False, default=dt.datetime.utcnow)
    latitude = Column(Text, nullable=True)
    longitude = Column(Text, nullable=True)
    verificationAttempts = Column(Integer, nullable=False, default=0)
    suspendedUntil = Column(DateTime, nullable=True)
    lastVerificationAt = Column(DateTime, nullable=True)


class Alert(Base):
    __tablename__ = "Alert"

    id = Column(Text, primary_key=True)
    bloodType = Column(Text, nullable=False)
    latitude = Column(Text, nullable=True)
    longitude = Column(Text, nullable=True)
    urgency = Column(String(8), nullable=False)
    unitsNeeded = Column(Text, nullable=False)
    searchRadius = Column(Text, nullable=False)
    description = Column(Text, nullable=True)
    hospitalId = Column(Text, ForeignKey("HospitalRegistration.id"), nullable=False)
    createdAt = Column(DateTime, nullable=False, default=dt.datetime.utcnow)
    updatedAt = Column(DateTime, nullable=False, default=dt.datetime.utcnow)
    status = Column(Text, nullable=False, default="PENDING")
    autoDetected = Column(Boolean, nullable=False, default=False)
    type = Column(Text, nullable=False, default="Blood")


class InventoryUnit(Base):
    __tablename__ = "InventoryUnit"

    id = Column(Text, primary_key=True)
    hospitalId = Column(Text, ForeignKey("HospitalRegistration.id"), nullable=False)
    bloodType = Column(Text, nullable=False)
    units = Column(Integer, nullable=False)
    expiryDate = Column(DateTime, nullable=False)
    reserved = Column(Boolean, nullable=False, default=False)
    reservedFor = Column(Text, nullable=True)
    createdAt = Column(DateTime, nullable=False, default=dt.datetime.utcnow)
    updatedAt = Column(DateTime, nullable=False, default=dt.datetime.utcnow)


class DonorResponseHistory(Base):
    __tablename__ = "DonorResponseHistory"

    id = Column(Text, primary_key=True)
    donorId = Column(Text, nullable=False)
    requestId = Column(Text, nullable=False)
    notifiedAt = Column(DateTime, nullable=False, default=dt.datetime.utcnow)
    respondedAt = Column(DateTime, nullable=True)
    responseTime = Column(Integer, nullable=True)
    status = Column(Text, nullable=False)
    confirmed = Column(Boolean, nullable=False, default=False)
    noShow = Column(Boolean, nullable=False, default=False)
    distance = Column(Double, nullable=True)
    score = Column(Double, nullable=True)
    createdAt = Column(DateTime, nullable=False, default=dt.datetime.utcnow)
    expectedArrival = Column(DateTime, nullable=True)


class AlertResponse(Base):
    __tablename__ = "AlertResponse"

    id = Column(Text, primary_key=True)
    alertId = Column(Text, nullable=False)
    donorId = Column(Text, nullable=False)
    status = Column(String(9), nullable=False, default="PENDING")
    createdAt = Column(DateTime, nullable=False, default=dt.datetime.utcnow)
    confirmed = Column(Boolean, nullable=False, default=False)


class AgentEvent(Base):
    __tablename__ = "AgentEvent"

    id = Column(Text, primary_key=True)
    type = Column(Text, nullable=False)
    payload = Column(JSONB, nullable=False)
    processed = Column(Boolean, nullable=False, default=False)
    agentType = Column(Text, nullable=True)
    createdAt = Column(DateTime, nullable=False, default=dt.datetime.utcnow)


class AgentDecision(Base):
    __tablename__ = "AgentDecision"

    id = Column(Text, primary_key=True)
    agentType = Column(Text, nullable=False)
    eventType = Column(Text, nullable=False)
    eventId = Column(Text, nullable=True)
    requestId = Column(Text, nullable=True)
    decision = Column(JSONB, nullable=False)
    confidence = Column(Double, nullable=True)
    createdAt = Column(DateTime, nullable=False, default=dt.datetime.utcnow)


class WorkflowState(Base):
    __tablename__ = "WorkflowState"

    id = Column(Text, primary_key=True)
    requestId = Column(Text, nullable=False)
    status = Column(Text, nullable=False)
    currentStep = Column(Text, nullable=False)
    metadata_ = Column("metadata", JSONB, nullable=False)
    fulfillmentPlan = Column(JSONB, nullable=True)
    createdAt = Column(DateTime, nullable=False, default=dt.datetime.utcnow)
    updatedAt = Column(DateTime, nullable=False, default=dt.datetime.utcnow)


class TransportRequest(Base):
    __tablename__ = "TransportRequest"

    id = Column(Text, primary_key=True)
    fromHospitalId = Column(Text, nullable=False)
    toHospitalId = Column(Text, nullable=False)
    bloodType = Column(Text, nullable=False)
    units = Column(Integer, nullable=False)
    status = Column(Text, nullable=False)
    eta = Column(DateTime, nullable=True)
    pickupTime = Column(DateTime, nullable=True)
    deliveryTime = Column(DateTime, nullable=True)
    transportMethod = Column(Text, nullable=True)
    createdAt = Column(DateTime, nullable=False, default=dt.datetime.utcnow)
    updatedAt = Column(DateTime, nullable=False, default=dt.datetime.utcnow)
