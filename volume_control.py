"""
ORION MK2 — volume_control.py
Set (and read) the Windows master volume via pycaw.

pycaw changed its API in 2024: AudioUtilities.GetSpeakers() now returns
an AudioDevice wrapper with an .EndpointVolume property, and the old
devices.Activate(...) call fails with
    'AudioDevice' object has no attribute 'Activate'
This module supports both the new and the old pycaw.
"""

from ctypes import POINTER, cast

from comtypes import CLSCTX_ALL
from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume


def _endpoint():
    """Return the speakers' IAudioEndpointVolume, on any pycaw version."""
    speakers = AudioUtilities.GetSpeakers()
    if hasattr(speakers, "EndpointVolume"):          # pycaw 2024 and newer
        return speakers.EndpointVolume
    interface = speakers.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)  # older pycaw
    return cast(interface, POINTER(IAudioEndpointVolume))


def set_volume(volume_level: float):
    """volume_level: 0.0 – 1.0"""
    level = max(0.0, min(1.0, float(volume_level)))
    _endpoint().SetMasterVolumeLevelScalar(level, None)


def get_volume() -> float:
    """Current master volume, 0.0 – 1.0"""
    return float(_endpoint().GetMasterVolumeLevelScalar())