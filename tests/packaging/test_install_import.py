import warnings


def test_import_clean_and_all_resolves() -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        import hyperly
    assert isinstance(hyperly.__version__, str) and hyperly.__version__
    for name in hyperly.__all__:
        assert getattr(hyperly, name) is not None
