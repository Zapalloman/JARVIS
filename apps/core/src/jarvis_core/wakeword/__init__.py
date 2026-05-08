"""Wake-word detection package."""

from .base import WakeWordDetector
from .openwakeword import OpenWakeWordDetector

__all__ = ["OpenWakeWordDetector", "WakeWordDetector"]
