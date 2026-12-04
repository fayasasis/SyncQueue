import pytest

from apps.rooms.services import codes


def test_generate_uses_unambiguous_alphabet():
    for _ in range(500):
        code = codes.generate()
        assert codes.is_valid(code)
        assert not set(code) & set("IO01")


@pytest.mark.parametrize("raw", ["nwc-842", " NWC 842 ", "NWC842", "nwc_842"])
def test_normalize_variants(raw):
    assert codes.normalize(raw) == "NWC842"


def test_display_format():
    assert codes.display("NWC842") == "NWC-842"


@pytest.mark.django_db
def test_allocate_returns_unused_code(monkeypatch):
    from apps.rooms.tests.factories import RoomFactory

    taken = RoomFactory(code="ABC234").code
    sequence = iter([taken, "XYZ789"])
    monkeypatch.setattr(codes, "generate", lambda: next(sequence))

    assert codes.allocate() == "XYZ789"
