import hyperly


def test_native_is_private_and_classes_live_in_public_modules() -> None:
    assert "_native" not in hyperly.__all__
    for name in hyperly.__all__:
        obj = getattr(hyperly, name)
        if isinstance(obj, type):
            assert obj.__module__.startswith("hyperly"), name
            assert not obj.__module__.startswith("hyperly._native"), name
