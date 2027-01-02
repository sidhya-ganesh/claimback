"""Database setup and tables for ClaimBack."""
import os
from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from dotenv import load_dotenv
from sqlalchemy import (Boolean, Date, DateTime, Float, ForeignKey, Numeric, String, Text,
                        create_engine, func)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

load_dotenv()
engine = create_engine(os.environ["DATABASE_URL"], pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine)


class Base(DeclarativeBase):
    pass


class Seller(Base):
    __tablename__ = "sellers"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)          # e.g. "seller_b"
    name: Mapped[Optional[str]] = mapped_column(String(200))
    clerk_user_id: Mapped[Optional[str]] = mapped_column(String(100), unique=True)  # for login later
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Shipment(Base):
    __tablename__ = "shipments"
    shipment_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    seller_id: Mapped[str] = mapped_column(ForeignKey("sellers.id"), index=True)
    tracking_number: Mapped[Optional[str]] = mapped_column(String(64))
    carrier: Mapped[str] = mapped_column(String(32), default="USPS")
    service: Mapped[str] = mapped_column(String(64))
    mailing_date: Mapped[Optional[date]] = mapped_column(Date)             # can be missing in real data
    status: Mapped[str] = mapped_column(String(32), index=True)
    last_scan_date: Mapped[Optional[date]] = mapped_column(Date)
    contents: Mapped[Optional[str]] = mapped_column(String(200))
    category: Mapped[Optional[str]] = mapped_column(String(32))
    declared_value: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    insured: Mapped[bool] = mapped_column(Boolean, default=False)
    insurance_amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=0)
    destination_type: Mapped[str] = mapped_column(String(16), default="domestic")
    surface_only: Mapped[bool] = mapped_column(Boolean, default=False)
    documents: Mapped[dict] = mapped_column(JSONB, default=dict)          # receipt, proof of value, etc.
    seller_note: Mapped[Optional[str]] = mapped_column(Text)
    existing_claim: Mapped[bool] = mapped_column(Boolean, default=False)
    note_label: Mapped[Optional[str]] = mapped_column(String(32))          # labeled once, at upload
    note_confidence: Mapped[Optional[float]] = mapped_column(Float)
    note_source: Mapped[Optional[str]] = mapped_column(String(16))         # "distilbert" or "llm"


class Claim(Base):
    __tablename__ = "claims"
    id: Mapped[int] = mapped_column(primary_key=True)
    shipment_id: Mapped[str] = mapped_column(ForeignKey("shipments.shipment_id"), unique=True)  # one claim per shipment
    seller_id: Mapped[str] = mapped_column(ForeignKey("sellers.id"), index=True)
    reason: Mapped[str] = mapped_column(String(32))
    amount: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    rules: Mapped[list] = mapped_column(JSONB, default=list)              # cited rule sections
    status: Mapped[str] = mapped_column(String(32), default="pending_approval")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


class AuditEvent(Base):
    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    seller_id: Mapped[str] = mapped_column(String(64), index=True)
    tool: Mapped[str] = mapped_column(String(64))
    args: Mapped[dict] = mapped_column(JSONB, default=dict)
    result: Mapped[dict] = mapped_column(JSONB, default=dict)