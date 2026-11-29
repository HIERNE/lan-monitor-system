"""REST: lịch sử tài nguyên của một máy (FR-15)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from backend.api.schemas.metrics_schema import MetricOut
from backend.repositories.client_repository import ClientRepository
from backend.repositories.metrics_repository import MAX_LIMIT, MetricsRepository

router = APIRouter(prefix="/api", tags=["metrics"])
_clients = ClientRepository()
_metrics = MetricsRepository()


@router.get("/clients/{client_id}/metrics", response_model=list[MetricOut])
def client_metrics(client_id: str, limit: int = Query(100, ge=1, le=MAX_LIMIT)):
    """Mẫu mới nhất trước. React muốn vẽ theo thời gian thì đảo ngược mảng."""
    if not _clients.exists(client_id):
        raise HTTPException(404, "Không tìm thấy máy")
    return [MetricOut.from_row(row) for row in _metrics.list_for_client(client_id, limit)]
