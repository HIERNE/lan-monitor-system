"""REST: mẫu tài nguyên hiện tại của một máy (FR-15)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from backend.auth.dependencies import AuthenticatedUser, require_roles
from backend.api.schemas.metrics_schema import MetricOut
from backend.repositories.client_repository import ClientRepository
from backend.repositories.metrics_repository import MAX_LIMIT, MetricsRepository

router = APIRouter(prefix="/api", tags=["metrics"])
_clients = ClientRepository()
_metrics = MetricsRepository()


@router.get("/clients/{client_id}/metrics", response_model=list[MetricOut])
def client_metrics(
    client_id: str,
    limit: int = Query(100, ge=1, le=MAX_LIMIT),
    _: AuthenticatedUser = Depends(require_roles("viewer", "operator", "admin")),
):
    """Trả về tối đa một mẫu hiện tại trong mảng để giữ tương thích API."""
    if not _clients.exists(client_id):
        raise HTTPException(404, "Không tìm thấy máy")
    return [MetricOut.from_row(row) for row in _metrics.list_for_client(client_id, limit)]
