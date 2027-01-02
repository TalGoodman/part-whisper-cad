"""Two sources disagree on some screw heads. The careful side is used for each question."""

from part_whisper.geometry import screws


def test_room_for_the_larger_head_and_hold_for_the_smaller_one() -> None:
    assert screws.PAN_HEAD["M3"].diameter == 6.0
    assert screws.PAN_HEAD["M3"].holds_over == 5.6
    assert screws.PAN_HEAD["M5"].diameter == 10.0
    assert screws.PAN_HEAD["M5"].holds_over == 9.5
    assert screws.PAN_HEAD["M4"].diameter == screws.PAN_HEAD["M4"].holds_over == 8.0
