"""NetworkX dependency intelligence and blast-radius endpoints."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.app.api.deps import Principal, require_permission
from backend.app.db.base import get_db
from backend.app.services.dependency import analyze_topology, calculate_blast_radius

router = APIRouter()


@router.get("/dependencies", tags=["Dependencies"])
def get_dependencies(
    principal: Principal = Depends(require_permission("services:read")),
    db: Session = Depends(get_db),
):
    return analyze_topology(db, principal.organization_id)


@router.get("/blast-radius/{service_id}", tags=["Dependencies"])
def get_blast_radius(
    service_id: str,
    principal: Principal = Depends(require_permission("services:read")),
    db: Session = Depends(get_db),
):
    result = calculate_blast_radius(db, principal.organization_id, service_id)
    if not result:
        raise HTTPException(status_code=404, detail="Service not found")
    return result
