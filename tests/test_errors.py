import errors


def test_known_code():
    assert errors.describe(319022) == "Point flight execution failed"
    assert errors.label(319022) == "kode 319022 – Point flight execution failed"


def test_success_and_empty():
    assert errors.describe(0) is None
    assert errors.describe(None) is None


def test_unknown_code():
    assert errors.describe(999999) == "Unknown error code 999999"


def test_dictionary_loaded():
    assert len(errors.CODES) > 300
