from datetime import datetime
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func
from sqlalchemy.orm import Session

from database import get_db_connection
from app.models.quotation_draft import QuotationDraft

router = APIRouter(prefix="/quotation-drafts", tags=["Quotation drafts"])


# ---------------- Schemas ----------------

class DraftSave(BaseModel):
    title: Optional[str] = None
    client_name: Optional[str] = None
    item_count: int = 0
    total: float = 0
    data: Dict[str, Any]
    created_by: Optional[str] = None


class DraftSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: Optional[str] = None
    client_name: Optional[str] = None
    item_count: int
    total: float
    created_by: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class DraftFull(DraftSummary):
    data: Dict[str, Any]


def _get_or_404(db: Session, draft_id: int) -> QuotationDraft:
    draft = db.get(QuotationDraft, draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail="Draft not found")
    return draft


def _apply(draft: QuotationDraft, payload: DraftSave) -> None:
    draft.title = (payload.title or "")[:255] or None
    draft.client_name = (payload.client_name or "")[:255] or None
    draft.item_count = max(0, payload.item_count)
    draft.total = payload.total or 0
    draft.data = payload.data
    if payload.created_by and not draft.created_by:
        draft.created_by = payload.created_by[:255]


# ---------------- Routes ----------------

@router.get("/", response_model=List[DraftSummary])
def list_drafts(db: Session = Depends(get_db_connection)):
    """All drafts, newest change first (without the heavy `data` field)."""
    return (
        db.query(QuotationDraft)
        .order_by(QuotationDraft.updated_at.desc().nullslast(), QuotationDraft.id.desc())
        .all()
    )


@router.get("/{draft_id}", response_model=DraftFull)
def get_draft(draft_id: int, db: Session = Depends(get_db_connection)):
    return _get_or_404(db, draft_id)


@router.post("/", response_model=DraftFull, status_code=201)
def create_draft(payload: DraftSave, db: Session = Depends(get_db_connection)):
    draft = QuotationDraft()
    _apply(draft, payload)
    db.add(draft)
    db.commit()
    db.refresh(draft)
    return draft


@router.put("/{draft_id}", response_model=DraftFull)
def update_draft(draft_id: int, payload: DraftSave, db: Session = Depends(get_db_connection)):
    draft = _get_or_404(db, draft_id)
    _apply(draft, payload)
    draft.updated_at = func.now()
    db.commit()
    db.refresh(draft)
    return draft


@router.delete("/{draft_id}", status_code=204)
def delete_draft(draft_id: int, db: Session = Depends(get_db_connection)):
    draft = _get_or_404(db, draft_id)
    db.delete(draft)
    db.commit()