from hyperly import Headers


def make() -> Headers:
    return Headers([("Content-Type", "text/plain"), ("Set-Cookie", "a=1"), ("set-cookie", "b=2")])


def test_case_insensitive_lookup() -> None:
    h = make()
    assert h["content-type"] == h["CONTENT-TYPE"] == "text/plain"
    assert "Content-type" in h and "x" not in h


def test_get_all_keeps_duplicates_in_order() -> None:
    assert make().get_all("SET-COOKIE") == ["a=1", "b=2"]
    assert make().get_all("missing") == []


def test_repeated_names_join() -> None:
    assert make()["set-cookie"] == "a=1, b=2"


def test_iteration_is_distinct_first_seen_casing() -> None:
    assert list(make()) == ["Content-Type", "Set-Cookie"]
    assert len(make()) == 2


def test_latin1_values_never_raise() -> None:
    h = Headers([("X", "caf\xe9 \xff")])
    assert h["x"] == "caf\xe9 \xff"
