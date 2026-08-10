from haemologix_agentic.domain.compatibility import compatible_donors, compatible_recipients


def test_o_negative_is_universal_donor():
    assert set(compatible_recipients("O-")) == {"O-", "O+", "A-", "A+", "B-", "B+", "AB-", "AB+"}


def test_ab_positive_is_universal_recipient():
    for donor_type in ["O-", "O+", "A-", "A+", "B-", "B+", "AB-", "AB+"]:
        assert "AB+" in compatible_recipients(donor_type)


def test_ab_positive_can_only_give_to_ab_positive():
    assert compatible_recipients("AB+") == ["AB+"]


def test_compatible_donors_is_inverse_of_compatible_recipients():
    for donor_type, recipients in [("O-", ["O-", "O+"]), ("A+", ["A+", "AB+"])]:
        for recipient in recipients:
            assert donor_type in compatible_donors(recipient)


def test_compatible_donors_for_ab_positive_includes_everyone():
    assert set(compatible_donors("AB+")) == {"O-", "O+", "A-", "A+", "B-", "B+", "AB-", "AB+"}


def test_compatible_donors_for_o_negative_is_only_o_negative():
    assert compatible_donors("O-") == ["O-"]
