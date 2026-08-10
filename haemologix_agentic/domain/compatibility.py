"""Blood type compatibility matrix, ported directly from the TS donor agent."""
from __future__ import annotations

DONOR_TO_RECIPIENTS: dict[str, list[str]] = {
    "O-": ["O-", "O+", "A-", "A+", "B-", "B+", "AB-", "AB+"],
    "O+": ["O+", "A+", "B+", "AB+"],
    "A-": ["A-", "A+", "AB-", "AB+"],
    "A+": ["A+", "AB+"],
    "B-": ["B-", "B+", "AB-", "AB+"],
    "B+": ["B+", "AB+"],
    "AB-": ["AB-", "AB+"],
    "AB+": ["AB+"],
}

RARE_BLOOD_TYPES = {"O-", "AB-"}
COMMON_BLOOD_TYPES = {"O+"}


def compatible_recipients(donor_type: str) -> list[str]:
    """Recipient blood types a given donor type can donate to."""
    return DONOR_TO_RECIPIENTS.get(donor_type, [])


def compatible_donors(recipient_type: str) -> list[str]:
    """Donor blood types that can donate to a given recipient type. Inverse of the donor matrix."""
    return [
        donor_type
        for donor_type, recipients in DONOR_TO_RECIPIENTS.items()
        if recipient_type in recipients
    ]
