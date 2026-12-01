"""Tiện ích thời gian & giờ mở cửa (thuần, dùng chung cho lọc in-memory và hậu kiểm).

Quy ước (PROJECT_SPEC Mục 5.3):
  * day_of_week: 0 = Chủ Nhật … 6 = Thứ Bảy  (= EXTRACT(DOW) của PostgreSQL).
  * close_time < open_time  => khung giờ qua đêm, phần sau 00:00 thuộc NGÀY HÔM SAU.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, time
from typing import Protocol

MINUTES_PER_DAY = 24 * 60


class OpeningHourLike(Protocol):
    @property
    def day_of_week(self) -> int: ...
    @property
    def open_time(self) -> time | None: ...
    @property
    def close_time(self) -> time | None: ...
    @property
    def is_closed(self) -> bool: ...


def to_minutes(t: time) -> int:
    return t.hour * 60 + t.minute


def day_of_week(d: date) -> int:
    """0 = Chủ Nhật … 6 = Thứ Bảy."""
    return d.isoweekday() % 7


def is_closed_on(hours: Iterable[OpeningHourLike], d: date) -> bool:
    dow = day_of_week(d)
    return any(h.day_of_week == dow and h.is_closed for h in hours)


def minutes_to_hhmm(m: int) -> str:
    """Phút trong ngày -> "HH:MM" (≥ 24:00 được viết tiếp, VD 24:30 cho 00:30 hôm sau)."""
    return f"{m // 60:02d}:{m % 60:02d}"


def opening_segments(hours: Iterable[OpeningHourLike], d: date) -> list[tuple[int, int]]:
    """Các khoảng mở cửa (phút) trong ngày `d`, đã sắp xếp; rỗng nếu ngày đó đóng cửa.

    Gồm khung của chính ngày `d` (qua đêm tính tới 24:00) và phần đuôi sau 00:00
    của khung qua đêm ngày hôm trước — cùng quy ước với `session_overlap_minutes`.
    """
    hours = list(hours)
    dow = day_of_week(d)
    prev_dow = (dow + 6) % 7
    if any(h.day_of_week == dow and h.is_closed for h in hours):
        return []
    segs: list[tuple[int, int]] = []
    for h in hours:
        if h.is_closed or h.open_time is None or h.close_time is None:
            continue
        o, c = to_minutes(h.open_time), to_minutes(h.close_time)
        if h.day_of_week == dow:
            segs.append((o, MINUTES_PER_DAY if c < o else c))
        elif h.day_of_week == prev_dow and c < o:
            segs.append((0, c))
    return sorted(segs)


def session_overlap_minutes(
    hours: Iterable[OpeningHourLike], d: date, start_min: int, end_min: int
) -> int | None:
    """Số phút mở cửa liên tục LỚN NHẤT của một khung giờ giao với [start_min, end_min) ngày `d`.

    * Trả None nếu ngày `d` đánh dấu `is_closed` hoặc không có khung giờ nào liên quan.
    * Khung qua đêm của ngày `d` (VD 18:00–02:00) được tính tới 24:00.
    * Phần đuôi sau 00:00 của khung qua đêm NGÀY HÔM TRƯỚC cũng được tính (VD 22:00–09:00).
    * Có thể trả số âm (khung giờ không giao) — nơi gọi so sánh với ngưỡng.
    Logic này PHẢI khớp câu SQL trong `PlaceRepository.fetch_available`.
    """
    hours = list(hours)
    dow = day_of_week(d)
    prev_dow = (dow + 6) % 7
    if any(h.day_of_week == dow and h.is_closed for h in hours):
        return None

    best: int | None = None
    for h in hours:
        if h.is_closed or h.open_time is None or h.close_time is None:
            continue
        o, c = to_minutes(h.open_time), to_minutes(h.close_time)
        overnight = c < o
        if h.day_of_week == dow:
            seg_start, seg_end = o, (MINUTES_PER_DAY if overnight else c)
        elif h.day_of_week == prev_dow and overnight:
            seg_start, seg_end = 0, c
        else:
            continue
        overlap = min(seg_end, end_min) - max(seg_start, start_min)
        best = overlap if best is None else max(best, overlap)
    return best
