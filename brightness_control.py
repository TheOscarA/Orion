import screen_brightness_control as sbc


def set_brightness(brightness_level):
    sbc.set_brightness(max(0, min(100, int(brightness_level))))


def get_brightness() -> int:
    """Current brightness of the main display, 0 – 100."""
    value = sbc.get_brightness()
    return int(value[0] if isinstance(value, (list, tuple)) else value)