import pytest

from app import grading


@pytest.mark.parametrize("kind,key,answer,expected", [
    ("single", "A", " A ", True),
    ("single", "A", "a", False),
    ("multiple", "AC", " c，A,a ", True),
    ("multiple", "AC", "CA", True),
    ("multiple", "AC", "A", False),
    ("multiple", "AC", "ABC", False),
    ("multiple", "AC", "A1C", False),
    ("blank", "Na Cl", "Ｎａ　Ｃｌ", True),
    ("blank", "CO", "Co", False),
    ("blank", "H2O", "H₂O", False),
    *[(kind, "A", "", False) for kind in ("single", "multiple", "blank")],
])
def test_compare(kind, key, answer, expected):
    assert grading.correct(kind, key, answer) is expected


@pytest.mark.parametrize("count,total,expected", [
    (0, 3, 0.0), (2, 3, 66.7), (3, 3, 100.0), (11, 12, 91.7), (1, 16, 6.3),
])
def test_score(count, total, expected):
    assert grading.score(count, total) == expected
