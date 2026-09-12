from tests.support.download_memory import MAX_SLOPE, MIB, growth_per_round


def test_a_climb_every_round_is_a_leak() -> None:
    assert growth_per_round([100 * MIB + i * 16 * MIB for i in range(25)]) > MAX_SLOPE


def test_a_single_step_and_noise_are_not() -> None:
    sizes = [(100 if i < 11 else 260) * MIB + (i % 3) * 5 * MIB for i in range(25)]  # the macOS CI run, roughly
    assert growth_per_round(sizes) <= MAX_SLOPE
