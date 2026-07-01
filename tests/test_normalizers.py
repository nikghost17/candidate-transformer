import pytest

from normalizers.dates import normalize_date
from normalizers.phone import normalize_phone
from normalizers.skills import canonicalize_skill


def test_phone_normalization_handles_common_variants():
    assert normalize_phone("(555) 123-4567") == "+15551234567"
    assert normalize_phone("555.123.4567") == "+15551234567"
    assert normalize_phone("555-123-4567 x123") == "+15551234567"
    assert normalize_phone("+44 7911 123456") == "+447911123456"
    assert normalize_phone("09876543210", default_country_code="+91") == "+919876543210"
    assert normalize_phone("+91 98765 43210") == "+919876543210"
    assert normalize_phone("0044 7911 123456") == "+447911123456"
    assert normalize_phone(None) is None


def test_skill_normalization_canonicalizes_common_variants():
    assert canonicalize_skill(" Python ") == "python"
    assert canonicalize_skill("Machine Learning") == "machine learning"
    assert canonicalize_skill("ML") == "machine learning"
    assert canonicalize_skill("C#") == "c#"
    assert canonicalize_skill("Data-Science") == "data science"


def test_date_normalization_standardizes_common_formats():
    assert normalize_date("2020-02-01") == "2020-02-01"
    assert normalize_date("02/01/2020") == "2020-02-01"
    assert normalize_date("Feb 1, 2020") == "2020-02-01"
    assert normalize_date("not a date") is None
