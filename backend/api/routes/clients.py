"""REST: danh sách và chi tiết máy (FR-14)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from backend.auth.dependencies import AuthenticatedUser, require_roles
from backend.api.schemas.client_schema import ClientOut, SummaryOut
from backend.repositories.client_repository import ClientRepository

router = APIRouter(prefix="/api", tags=["clients"])
_clients = ClientRepository()


@router.get("/clients", response_model=list[ClientOut])
def list_clients(
    status: str | None = Query(None, pattern="^(Online|Offline)$"),
    _: AuthenticatedUser = Depends(require_roles("viewer", "operator", "admin")),
):
    return [ClientOut.from_row(row) for row in _clients.list_all(status)]


@router.get("/summary", response_model=SummaryOut)
def summary(_: AuthenticatedUser = Depends(require_roles("viewer", "operator", "admin"))):
    counts = _clients.count_by_status()
    return SummaryOut(
        total=counts["Online"] + counts["Offline"],
        online=counts["Online"],
        offline=counts["Offline"],
    )


@router.get("/clients/{client_id}", response_model=ClientOut)
def get_client(
    client_id: str,
    _: AuthenticatedUser = Depends(require_roles("viewer", "operator", "admin")),
):
    row = _clients.get(client_id)
    if row is None:
        raise HTTPException(404, "Không tìm thấy máy")
    return ClientOut.from_row(row)
