"""Lỗi nghiệp vụ & Global Exception Handlers tiếng Việt thân thiện (PROJECT_SPEC Mục 11).

Cấu trúc JSON thống nhất cho mọi lỗi trả về Frontend:
{ "error": { "code": "...", "message": "...", "details": {...}, "request_id": "..." } }
"""

from __future__ import annotations

import logging
import re
import uuid
from collections.abc import Awaitable, Callable, Sequence
from typing import Any

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import Response

logger = logging.getLogger(__name__)

# Tên trường thân thiện bằng tiếng Việt cho thông báo lỗi đầu vào
_FIELD_LABELS_VI: dict[str, str] = {
    "destination_slug": "Điểm đến",
    "start_date": "Ngày khởi hành",
    "end_date": "Ngày kết thúc",
    "num_travelers": "Số lượng du khách",
    "travel_group_type": "Nhóm du khách",
    "budget_target_vnd": "Ngân sách dự kiến",
    "accommodation_per_room_night_vnd": "Chi phí lưu trú mỗi đêm",
    "pace": "Nhịp độ lịch trình",
    "share_code": "Mã lịch trình",
    "slot_id": "Ô hoạt động",
    "place_id": "Địa điểm",
    "locked_slot_ids": "Danh sách ô đã khóa",
    "replacements": "Danh sách điểm thay thế",
    "mode": "Chế độ tính lại",
}

_HTTP_STATUS_VI: dict[int, tuple[str, str]] = {
    400: ("BAD_REQUEST", "Yêu cầu không hợp lệ. Vui lòng kiểm tra lại thông tin gửi lên."),
    401: ("UNAUTHORIZED", "Bạn không có quyền thực hiện thao tác này."),
    403: ("FORBIDDEN", "Quyền truy cập bị từ chối."),
    404: ("NOT_FOUND", "Không tìm thấy nội dung hoặc đường dẫn yêu cầu."),
    405: ("METHOD_NOT_ALLOWED", "Phương thức truy cập không được hỗ trợ."),
    408: ("REQUEST_TIMEOUT", "Yêu cầu xử lý quá thời gian chờ. Vui lòng thử lại."),
    413: ("PAYLOAD_TOO_LARGE", "Dữ liệu gửi lên vượt quá dung lượng cho phép."),
    429: ("RATE_LIMITED", "Bạn đã thao tác quá nhanh. Vui lòng đợi ít phút rồi thử lại."),
    502: ("BAD_GATEWAY", "Dịch vụ phụ trợ tạm thời gián đoạn. Vui lòng thử lại sau giây lát."),
    503: (
        "SERVICE_UNAVAILABLE",
        "Hệ thống đang tạm thời quá tải hoặc bảo trì. Vui lòng thử lại sau giây lát.",
    ),
    504: ("GATEWAY_TIMEOUT", "Hệ thống phản hồi quá thời gian chờ. Vui lòng thử lại."),
}

_DEFAULT_ENGLISH_DETAILS = {
    "bad request",
    "unauthorized",
    "forbidden",
    "not found",
    "method not allowed",
    "request timeout",
    "too many requests",
    "internal server error",
    "bad gateway",
    "service unavailable",
    "gateway timeout",
}


class AppError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = 400,
        details: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details or {}
        self.headers = headers or {}


def not_found(code: str, message: str) -> AppError:
    return AppError(code, message, 404)


def _request_id(request: Request) -> str:
    return getattr(request.state, "request_id", "-")


def _cors_error_headers(
    request: Request,
    allowed_origins: Sequence[str],
    allowed_origin_regex: str | None = None,
) -> dict[str, str]:
    """Đảm bảo phản hồi lỗi 500 ngoài CORSMiddleware vẫn có CORS header cho Frontend đọc được."""
    origin = request.headers.get("origin")
    if not origin:
        return {}
    normalized = origin.rstrip("/")
    matched = normalized in allowed_origins or "*" in allowed_origins
    if not matched and allowed_origin_regex:
        matched = bool(re.match(allowed_origin_regex, normalized))
    if not matched:
        return {}
    return {
        "Access-Control-Allow-Origin": origin,
        "Access-Control-Expose-Headers": "X-Request-ID",
        "Vary": "Origin",
    }


def _translate_validation_item(err: dict[str, Any]) -> str:
    """Chuyển thông báo lỗi mặc định tiếng Anh của Pydantic v2 sang tiếng Việt dễ hiểu."""
    raw_msg = str(err.get("msg", ""))
    err_type = str(err.get("type", ""))
    ctx = err.get("ctx") or {}
    raw_loc = list(err.get("loc", ()))
    if raw_loc and raw_loc[0] in {"body", "query", "path", "header", "cookie"}:
        raw_loc = raw_loc[1:]
    loc = [str(x) for x in raw_loc]
    field_key = loc[-1] if loc else ""
    label = _FIELD_LABELS_VI.get(field_key, field_key or "Trường dữ liệu")

    # Giữ nguyên thông báo tiếng Việt từ custom validator (`Value error, ...`)
    if raw_msg.startswith("Value error, "):
        return raw_msg[len("Value error, ") :]

    if err_type == "missing":
        return f"Vui lòng nhập {label.lower()}."
    if err_type == "extra_forbidden":
        return f"Trường '{field_key}' không được phép trong yêu cầu."
    if err_type == "json_invalid":
        return "Định dạng dữ liệu JSON gửi lên không hợp lệ."
    if err_type in {"int_parsing", "int_type"}:
        return f"{label} phải là số nguyên hợp lệ."
    if err_type in {"float_parsing", "float_type"}:
        return f"{label} phải là giá trị số hợp lệ."
    if err_type in {"date_from_datetime_parsing", "date_parsing", "date_type"}:
        return f"{label} không đúng định dạng ngày (YYYY-MM-DD)."
    if err_type == "greater_than_equal" and "ge" in ctx:
        return f"{label} phải lớn hơn hoặc bằng {ctx['ge']}."
    if err_type == "greater_than" and "gt" in ctx:
        return f"{label} phải lớn hơn {ctx['gt']}."
    if err_type == "less_than_equal" and "le" in ctx:
        return f"{label} không được vượt quá {ctx['le']}."
    if err_type == "less_than" and "lt" in ctx:
        return f"{label} phải nhỏ hơn {ctx['lt']}."
    if err_type in {"string_too_short"} and "min_length" in ctx:
        return f"{label} cần tối thiểu {ctx['min_length']} ký tự."
    if err_type in {"string_too_long"} and "max_length" in ctx:
        return f"{label} không được vượt quá {ctx['max_length']} ký tự."
    if err_type in {"literal_error", "enum"}:
        return f"Giá trị của {label.lower()} không nằm trong danh sách hỗ trợ."
    return raw_msg or f"{label} không hợp lệ."


def error_response(
    request: Request,
    status_code: int,
    code: str,
    message: str,
    details: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    merged_headers = {"X-Request-ID": _request_id(request)}
    if headers:
        merged_headers.update(headers)
    body = {
        "error": {
            "code": code,
            "message": message,
            "details": details or {},
            "request_id": _request_id(request),
        }
    }
    return JSONResponse(jsonable_encoder(body), status_code=status_code, headers=merged_headers)


async def request_id_middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    rid = request.headers.get("X-Request-ID") or f"req_{uuid.uuid4().hex[:16]}"
    request.state.request_id = rid
    response = await call_next(request)
    response.headers["X-Request-ID"] = rid
    return response


def install_exception_handlers(
    app: FastAPI,
    *,
    allowed_origins: Sequence[str] = (),
    allowed_origin_regex: str | None = None,
) -> None:
    """Đăng ký toàn bộ global exception handlers với thông báo tiếng Việt thân thiện."""

    @app.exception_handler(AppError)
    async def _app_error(request: Request, exc: AppError) -> JSONResponse:
        return error_response(
            request, exc.status_code, exc.code, exc.message, exc.details, exc.headers
        )

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [
            {
                "loc": list(e.get("loc", ())),
                "msg": _translate_validation_item(e),
                "type": e.get("type", ""),
            }
            for e in exc.errors()
        ]
        lead_msg = (
            errors[0]["msg"]
            if errors
            else "Dữ liệu đầu vào không hợp lệ. Vui lòng kiểm tra lại thông tin chuyến đi."
        )
        return error_response(
            request,
            422,
            "VALIDATION_ERROR",
            lead_msg,
            {"errors": errors},
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        default_code, default_vi_msg = _HTTP_STATUS_VI.get(
            exc.status_code,
            ("HTTP_ERROR", "Yêu cầu không thể thực hiện. Vui lòng thử lại."),
        )
        raw_detail = str(exc.detail or "").strip()
        message = (
            default_vi_msg
            if not raw_detail or raw_detail.lower() in _DEFAULT_ENGLISH_DETAILS
            else raw_detail
        )
        return error_response(request, exc.status_code, default_code, message)

    @app.exception_handler(SQLAlchemyError)
    async def _database_error(request: Request, exc: SQLAlchemyError) -> JSONResponse:
        logger.error(
            "Lỗi kết nối/truy vấn PostgreSQL (request_id=%s): %s",
            _request_id(request),
            exc.__class__.__name__,
        )
        return error_response(
            request,
            503,
            "DATABASE_UNAVAILABLE",
            "Kết nối cơ sở dữ liệu tạm thời gián đoạn. Vui lòng thử lại sau giây lát.",
        )

    @app.exception_handler(TimeoutError)
    async def _timeout_error(request: Request, exc: TimeoutError) -> JSONResponse:
        logger.warning("Yêu cầu quá thời gian chờ (request_id=%s)", _request_id(request))
        return error_response(
            request,
            504,
            "REQUEST_TIMEOUT",
            "Hệ thống xử lý quá thời gian chờ. Vui lòng thử lại sau giây lát.",
        )

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Lỗi hệ thống không xác định (request_id=%s)", _request_id(request))
        cors_headers = _cors_error_headers(request, allowed_origins, allowed_origin_regex)
        return error_response(
            request,
            500,
            "INTERNAL_ERROR",
            "Hệ thống đang gặp sự cố tạm thời. Vui lòng thử lại sau ít phút.",
            headers=cors_headers,
        )
