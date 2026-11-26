from sqlalchemy import Column, DateTime, Integer, Numeric, String, func
from sqlalchemy.dialects.postgresql import JSONB

from database import Base, engine


class QuotationDraft(Base):
    """An unpublished quotation. The whole page state (items, customer, subject,
    remarks, warranty) is kept as JSON in `data`, so the frontend can change
    without needing database migrations."""

    __tablename__ = "quotation_drafts"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(255), nullable=True)        # e.g. subject or customer name, for the list
    client_name = Column(String(255), nullable=True)
    item_count = Column(Integer, nullable=False, default=0)
    total = Column(Numeric(14, 2), nullable=False, default=0)
    data = Column(JSONB, nullable=False, default=dict)
    created_by = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


# The app has no migration step for new tables, so create this one if it is missing.
# checkfirst=True: does nothing when the table already exists.
QuotationDraft.__table__.create(bind=engine, checkfirst=True)