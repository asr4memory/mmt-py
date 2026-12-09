"""Timecode arithmetic shared by the subtitle formats."""

from decimal import Decimal


def hhmmssmmm(seconds: float, *, millisecond_separator: str = '.') -> str:
    """Format seconds as HH:MM:SS.mmm.

    Hours are not truncated at 24 and are always at least two digits.
    Milliseconds are truncated, not rounded, so that a cue never ends after
    the next one starts because of rounding.
    """
    # Truncated from the shortest decimal representation of the float, so
    # that 1.001, stored slightly below 1.001, is not truncated to 1.000.
    total_milliseconds = int(Decimal(str(seconds)) * 1000)
    milliseconds = total_milliseconds % 1000
    total_seconds = total_milliseconds // 1000
    hours, remainder = divmod(total_seconds, 3600)
    minutes, whole_seconds = divmod(remainder, 60)

    return (
        f'{hours:02d}:{minutes:02d}:{whole_seconds:02d}'
        f'{millisecond_separator}{milliseconds:03d}'
    )


def hhmmss(seconds: float) -> str:
    """Format seconds as HH:MM:SS, truncated to whole seconds.

    Hours are not truncated at 24 and are always at least two digits.
    """
    hours, remainder = divmod(int(seconds), 3600)
    minutes, whole_seconds = divmod(remainder, 60)

    return f'{hours:02d}:{minutes:02d}:{whole_seconds:02d}'


def hmmsst(seconds: float) -> str:
    """Format seconds as H:MM:SS.t, truncated to tenths of a second.

    Hours are not padded. Minutes and seconds have two digits.
    """
    # Truncated from the shortest decimal representation of the float, as in
    # hhmmssmmm, so that a value stored slightly below its decimal value keeps
    # its last tenth.
    total_tenths = int(Decimal(str(seconds)) * 10)
    tenths = total_tenths % 10
    hours, remainder = divmod(total_tenths // 10, 3600)
    minutes, whole_seconds = divmod(remainder, 60)

    return f'{hours}:{minutes:02d}:{whole_seconds:02d}.{tenths}'
