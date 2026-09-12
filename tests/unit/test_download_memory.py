from tests.support.download_memory import MAX_SLOPE, MIB, median_slope


def test_a_climb_every_round_is_a_leak() -> None:
    assert median_slope([100 * MIB + i * 16 * MIB for i in range(25)]) > MAX_SLOPE


def test_a_single_step_and_noise_are_not() -> None:
    sizes = [(100 if i < 12 else 220) * MIB + (i % 3) * 5 * MIB for i in range(25)]
    assert median_slope(sizes) <= MAX_SLOPE
