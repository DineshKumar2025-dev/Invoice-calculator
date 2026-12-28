from sqlalchemy import Column, DateTime, Float, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase
from datetime import datetime


class Base(DeclarativeBase):
    pass


class Invoice(Base):
    __tablename__ = "invoices"

    id = Column(Integer, primary_key=True, index=True)
    vendor = Column(String, nullable=True)
    invoice_number = Column(String, nullable=True)
    invoice_date = Column(String, nullable=True)
    due_date = Column(String, nullable=True)
    subtotal = Column(Float, nullable=True)
    tax = Column(Float, nullable=True)
    total = Column(Float, nullable=True)
    currency = Column(String, default="INR")
    line_items = Column(Text, default="[]")
    validation = Column(Text, default="[]")
    status = Column(String, default="Needs review")
    source_file = Column(String)
    file_hash = Column(String, index=True)
    raw_text = Column(Text)
    confidence = Column(Float, default=0)
    clerk_decision = Column(String)
    decision_note = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)
