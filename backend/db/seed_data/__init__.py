"""Registry các điểm đến được seed. Thêm điểm đến mới: tạo module + đăng ký vào ALL_DESTINATIONS."""

from ._types import DestinationSeed, PlaceSeed
from .da_lat import DESTINATION as DA_LAT
from .da_nang import DESTINATION as DA_NANG
from .phu_quoc import DESTINATION as PHU_QUOC

ALL_DESTINATIONS: tuple[DestinationSeed, ...] = (DA_LAT, DA_NANG, PHU_QUOC)

__all__ = ["ALL_DESTINATIONS", "DestinationSeed", "PlaceSeed"]
