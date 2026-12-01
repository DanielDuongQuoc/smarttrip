"""FastAPI dependencies dùng chung cho các router."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_session
from app.core.redis import get_redis
from app.services.ai_planner_service import AIPlannerService
from app.services.itinerary_service import ItineraryService
from app.services.weather_service import WeatherService


def get_weather_service(request: Request) -> WeatherService:
    return request.app.state.weather_service  # type: ignore[no-any-return]


def get_ai_planner(request: Request) -> AIPlannerService:
    return request.app.state.ai_planner  # type: ignore[no-any-return]


async def get_itinerary_service(
    session: Annotated[AsyncSession, Depends(get_session)],
    weather: Annotated[WeatherService, Depends(get_weather_service)],
    planner: Annotated[AIPlannerService, Depends(get_ai_planner)],
) -> AsyncIterator[ItineraryService]:
    yield ItineraryService(
        session, cache=get_redis(), weather=weather, planner=planner, settings=get_settings()
    )
