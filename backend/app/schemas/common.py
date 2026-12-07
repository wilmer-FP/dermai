from typing import Any, Generic, TypeVar

from pydantic import BaseModel

T = TypeVar("T")

# Shape FastAPI expects for the `responses` argument of a route (extra OpenAPI responses).
OpenApiResponses = dict[int | str, dict[str, Any]]


class Page(BaseModel, Generic[T]):
    """Respuesta paginada."""

    items: list[T]
    total: int
    limit: int
    offset: int


class ErrorResponse(BaseModel):
    detail: str
