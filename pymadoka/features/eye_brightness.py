"""This module contains the classes used to control the Eye Brightness feature (LED brightness of the controller).

Deprecated: use `pymadoka.features.display.Display` and its `ring_brightness`.
Parameter 0x33 is the brightness of the status ring around the display, one of
the levels of the display feature, and the controller no longer polls this
class. It is kept so that code building it directly keeps working.

`Controller.eye_brightness` is an `EyeBrightnessAlias` for one release, so
code written against it (the Home Assistant integration) keeps working while
it moves to `Controller.display`.
"""

from typing import Dict
from pymadoka.feature import Feature, FeatureStatus
from pymadoka.connection import Connection
from pymadoka.features.display import Display, DisplayStatus


class EyeBrightnessStatus(FeatureStatus):

    """
    This class is used to store the controller eye (LED) brightness level.

    Attributes:
        brightness (int): Brightness level (0-19)
    """
    EYE_BRIGHTNESS_IDX = 0x33

    def __init__(self, brightness: int):
        """Inits the feature with the brightness level.

        Args:
            brightness (int): Brightness level (0-19)
        """
        self.brightness = brightness

    def set_values(self, values: Dict[int, bytearray]):
        """See base class."""
        self.brightness = values[self.EYE_BRIGHTNESS_IDX][0]

    def get_values(self) -> Dict[int, bytearray]:
        """See base class."""
        return {self.EYE_BRIGHTNESS_IDX: bytes([self.brightness])}


class EyeBrightness(Feature):

    """
    This class is used to retrieve and update the controller eye (LED) brightness.

    Attributes:
        status (EyeBrightnessStatus): Current status
    """
    def __init__(self, connection: Connection):
        """See base class."""
        self.status = None
        super().__init__(connection)

    def query_cmd_id(self) -> int:
        """See base class."""
        return 770

    def update_cmd_id(self) -> int:
        """See base class."""
        return 17154

    def new_status(self) -> FeatureStatus:
        """See base class."""
        return EyeBrightnessStatus(0)


class EyeBrightnessAlias:

    """
    Deprecated `Controller.eye_brightness`: a view of `Display.ring_brightness`.

    It answers `status`, `query()` and `update()` the way `EyeBrightness`
    did, on the display feature underneath. It is not a `Feature`, so
    `Controller.update()` does not poll it: the ring level comes with the
    display block, which is read once per poll.

    Attributes:
        status (EyeBrightnessStatus): The ring level of the last display read
            or write, None until there is one
    """
    def __init__(self, display: Display):
        """Inits the alias on the display feature it reads and writes.

        Args:
            display (Display): The display feature of the controller
        """
        self._display = display

    @property
    def status(self) -> EyeBrightnessStatus:
        status = self._display.status
        if status is None or status.ring_brightness is None:
            return None
        return EyeBrightnessStatus(status.ring_brightness)

    async def query(self) -> EyeBrightnessStatus:
        """Read the display block and return its ring level."""
        await self._display.query()
        return self.status

    async def update(self, update_status: EyeBrightnessStatus) -> EyeBrightnessStatus:
        """Write the ring level, leaving the other display levels alone."""
        await self._display.update(DisplayStatus(ring_brightness=update_status.brightness))
        return self.status
