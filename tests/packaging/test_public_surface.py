import hyperly


def test_native_is_private_and_classes_live_in_public_modules() -> None:
    assert "_native" not in hyperly.__all__
    for name in hyperly.__all__:
        obj = getattr(hyperly, name)
        if isinstance(obj, type) and name not in {  # exceptions are defined in Rust
            "HyperlyError", "InvalidRequestError", "BodyTooLargeError", "TransportError",
            "DnsError", "ConnectError", "TimeoutError",
        }:
            assert obj.__module__.startswith("hyperly")
            assert not obj.__module__.startswith("hyperly._native")
