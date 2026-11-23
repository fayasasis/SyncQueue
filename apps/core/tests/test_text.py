from apps.core.text import ascii_fold, collapse_ws


def test_ascii_fold_removes_diacritics_and_casefolds():
    assert ascii_fold("Beyoncé CAFÉ") == "beyonce cafe"


def test_collapse_ws_trims_and_collapses_whitespace():
    assert collapse_ws("  late\t night\n drive  ") == "late night drive"
