"""REST API lịch trình — prefix /api.

| Method | Path                                         | Rate limit                         |
|--------|----------------------------------------------|------------------------------------|
| GET    | /api/destinations                            | –                                  |
| POST   | /api/itineraries/generate                    | 10 / giờ / IP (gọi Gemini)         |
| GET    | /api/itineraries/{share_code}                | –                                  |
| POST   | /api/itineraries/{share_code}/recalculate    | mode=ai: chung 10/giờ · fast: 120/giờ |
| GET    | /api/places/alternatives                     | –                                  |
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Path, Query, Request, Response, status

from app.core.rate_limit import generate_limiter, recalc_fast_limiter
from app.routers.deps import get_itinerary_service
from app.schemas.itinerary import (
    AlternativesResponse,
    DestinationOut,
    ItineraryGenerateRequest,
    ItineraryResponse,
    RecalculateRequest,
)
from app.services.itinerary_service import ItineraryService

router = APIRouter(prefix="/api")

_generate_limiter = generate_limiter()
_recalc_fast_limiter = recalc_fast_limiter()

ShareCode = Annotated[str, Path(min_length=4, max_length=12, examples=["dl-9x2k1"])]
Service = Annotated[ItineraryService, Depends(get_itinerary_service)]


@router.get(
    "/destinations",
    response_model=list[DestinationOut],
    tags=["destinations"],
    summary="Danh sách điểm đến đang kích hoạt",
)
async def list_destinations(service: Service) -> list[DestinationOut]:
    return await service.list_destinations()


@router.post(
    "/itineraries/generate",
    response_model=ItineraryResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["itineraries"],
    summary="Tạo lịch trình mới (AI + hậu kiểm), lưu DB với share_code 8 ký tự",
    dependencies=[Depends(_generate_limiter)],
)
async def generate_itinerary(body: ItineraryGenerateRequest, service: Service) -> ItineraryResponse:
    return await service.generate(body)


@router.get(
    "/itineraries/{share_code}",
    response_model=ItineraryResponse,
    tags=["itineraries"],
    summary="Chi tiết lịch trình theo share_code (xem / chia sẻ)",
)
async def get_itinerary(share_code: ShareCode, service: Service) -> ItineraryResponse:
    return await service.get(share_code)


@router.post(
    "/itineraries/{share_code}/recalculate",
    response_model=ItineraryResponse,
    tags=["itineraries"],
    summary="Tính lại: giữ slot đã khóa, áp ngân sách mới, xếp lại phần còn lại",
    description=(
        "Gửi kèm header `X-Owner-Token` (nhận khi tạo lịch trình) để cập nhật TẠI CHỖ. "
        "Không có/ sai token -> tạo BẢN SAO mới (share_code mới, `forked_from` = mã cũ, "
        "trả `owner_token` mới)."
    ),
)
async def recalculate_itinerary(
    share_code: ShareCode,
    body: RecalculateRequest,
    request: Request,
    response: Response,
    service: Service,
    x_owner_token: Annotated[str | None, Header(alias="X-Owner-Token")] = None,
) -> ItineraryResponse:
    limiter = _generate_limiter if body.mode == "ai" else _recalc_fast_limiter
    await limiter.hit(request, response)
    result = await service.recalculate(share_code, body, x_owner_token)
    if result.forked_from:
        response.status_code = status.HTTP_201_CREATED
    return result


@router.get(
    "/places/alternatives",
    response_model=AlternativesResponse,
    tags=["places"],
    summary="4–5 địa điểm thay thế cùng buổi trong bán kính quanh điểm hiện tại",
)
async def place_alternatives(
    service: Service,
    share_code: Annotated[str, Query(min_length=4, max_length=12)],
    slot_id: Annotated[str, Query(min_length=3, max_length=32)],
    limit: Annotated[int, Query(ge=1, le=10)] = 5,
    radius_km: Annotated[float, Query(gt=0, le=10)] = 3.0,
) -> AlternativesResponse:
    return await service.alternatives(share_code, slot_id, limit=limit, radius_km=radius_km)
