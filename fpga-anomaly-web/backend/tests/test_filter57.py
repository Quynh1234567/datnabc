import pytest

from app.filter57 import FiveOfSeven


def run(flags):
    f = FiveOfSeven()
    return [f.push(x) for x in flags]


def test_warmup_window_size_and_no_early_alarm():
    out = run([1, 1, 1, 1])
    assert [o["window_size"] for o in out] == [1, 2, 3, 4]
    assert [o["votes"] for o in out] == [1, 2, 3, 4]
    assert all(o["alarm"] == 0 for o in out)


def test_alarm_at_five_votes_before_window_full():
    out = run([1, 1, 1, 1, 1])
    assert out[-1] == {"votes": 5, "window_size": 5, "alarm": 1}


def test_four_of_seven_is_not_alarm():
    out = run([1, 0, 1, 0, 1, 0, 1])
    assert out[-1] == {"votes": 4, "window_size": 7, "alarm": 0}


def test_five_of_seven_alarm_and_sliding_window():
    out = run([1, 1, 0, 1, 0, 1, 1, 0, 0])
    assert [o["votes"] for o in out[6:]] == [5, 4, 3]   # window slides: oldest flag drops out
    assert [o["alarm"] for o in out[6:]] == [1, 0, 0]
    assert all(o["window_size"] == 7 for o in out[6:])


def test_single_flag_never_alarms():
    out = run([0] * 10 + [1] + [0] * 10)
    assert max(o["alarm"] for o in out) == 0


def test_reset():
    f = FiveOfSeven()
    for _ in range(7):
        f.push(1)
    f.reset()
    assert f.push(1) == {"votes": 1, "window_size": 1, "alarm": 0}


def test_flag_must_be_binary():
    with pytest.raises(ValueError):
        FiveOfSeven().push(2)


def test_filter_does_not_change_input():
    flags = [1, 0, 1, 1, 0, 1, 1]
    copy = list(flags)
    run(flags)
    assert flags == copy
