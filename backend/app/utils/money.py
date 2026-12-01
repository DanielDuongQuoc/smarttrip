"""Tiện ích tiền tệ: VND luôn là số nguyên."""

from __future__ import annotations

import math

from app.core.constants import CostTier


def round_up_to_1000(amount: float) -> int:
    """Làm tròn LÊN tới 1.000đ (khử sai số float trước khi ceil)."""
    return int(math.ceil(round(amount, 6) / 1000.0)) * 1000


def cost_tier_for(cost_vnd: int) -> CostTier:
    """Phải khớp ràng buộc `ck_places_cost_tier` trong schema.sql."""
    if cost_vnd <= 0:
        return "FREE"
    if cost_vnd <= 150_000:
        return "BUDGET"
    if cost_vnd <= 500_000:
        return "MODERATE"
    return "LUXURY"
