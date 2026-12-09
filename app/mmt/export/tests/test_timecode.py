from mmt.export.timecode import hhmmss, hhmmssmmm, hmmsst


def test_zero_is_written_with_every_field_present():
    assert hhmmssmmm(0.0) == '00:00:00.000'


def test_every_field_is_padded_to_its_width():
    assert hhmmssmmm(3661.007) == '01:01:01.007'


def test_milliseconds_are_truncated_and_not_rounded():
    assert hhmmssmmm(1.9999) == '00:00:01.999'


def test_a_value_stored_below_its_decimal_keeps_its_last_millisecond():
    # 1.001 is stored slightly below 1.001, so 1.001 * 1000 is below 1001.
    assert hhmmssmmm(1.001) == '00:00:01.001'


def test_hours_are_not_truncated_at_24():
    # 25 hours and one second.
    assert hhmmssmmm(90001.0) == '25:00:01.000'


def test_the_millisecond_separator_can_be_a_comma():
    assert hhmmssmmm(4.2, millisecond_separator=',') == '00:00:04,200'


def test_hhmmss_truncates_to_whole_seconds():
    assert hhmmss(3661.999) == '01:01:01'


def test_hhmmss_does_not_truncate_hours_at_24():
    assert hhmmss(90001.0) == '25:00:01'


def test_hmmsst_pads_minutes_and_seconds_but_not_hours():
    assert hmmsst(0.0) == '0:00:00.0'
    assert hmmsst(36003.25) == '10:00:03.2'


def test_hmmsst_truncates_to_tenths():
    assert hmmsst(3.4999) == '0:00:03.4'
    assert hmmsst(0.3) == '0:00:00.3'
    assert hmmsst(2.3) == '0:00:02.3'
