"""SQLAlchemy ORM models matching Blueprint v1.2 Section 18."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Campaign(Base):
    __tablename__ = "campaigns"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    request_text: Mapped[str] = mapped_column(Text, nullable=False)
    brief_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    sim_date: Mapped[date] = mapped_column(Date, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    campaign_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False
    )
    role: Mapped[str] = mapped_column(Text, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Creator(Base):
    __tablename__ = "creators"

    code: Mapped[str] = mapped_column(Text, primary_key=True)
    category: Mapped[str] = mapped_column(Text, nullable=False)
    subs_as_of: Mapped[int] = mapped_column(BigInteger, nullable=False)
    reliability: Mapped[float] = mapped_column(Numeric(6, 4), nullable=False)
    sim_price: Mapped[int] = mapped_column(BigInteger, nullable=False)


class ModelRun(Base):
    __tablename__ = "model_runs"

    version: Mapped[str] = mapped_column(Text, primary_key=True)
    data_hash: Mapped[str] = mapped_column(Text, nullable=False)
    metrics_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Prediction(Base):
    __tablename__ = "predictions"
    __table_args__ = (
        CheckConstraint("p10 <= p50 AND p50 <= p90", name="ck_predictions_quantile_order"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    creator_code: Mapped[str] = mapped_column(
        Text, ForeignKey("creators.code", ondelete="CASCADE"), nullable=False
    )
    model_version: Mapped[str] = mapped_column(
        Text, ForeignKey("model_runs.version", ondelete="CASCADE"), nullable=False
    )
    as_of_date: Mapped[date] = mapped_column(Date, nullable=False)
    p10: Mapped[int] = mapped_column(BigInteger, nullable=False)
    p50: Mapped[int] = mapped_column(BigInteger, nullable=False)
    p90: Mapped[int] = mapped_column(BigInteger, nullable=False)
    likes: Mapped[int] = mapped_column(BigInteger, nullable=False)


class Plan(Base):
    __tablename__ = "plans"
    __table_args__ = (
        UniqueConstraint("campaign_id", "version", name="uq_plans_campaign_version"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    campaign_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    scenario: Mapped[str] = mapped_column(Text, nullable=False)
    budget: Mapped[int] = mapped_column(BigInteger, nullable=False)
    reserve: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="draft")
    totals_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)


class PlanItem(Base):
    __tablename__ = "plan_items"
    __table_args__ = (
        CheckConstraint("posts IN (1, 2)", name="ck_plan_items_posts_1_or_2"),
    )

    plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("plans.id", ondelete="CASCADE"), primary_key=True
    )
    creator_code: Mapped[str] = mapped_column(
        Text, ForeignKey("creators.code", ondelete="CASCADE"), primary_key=True
    )
    prediction_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("predictions.id", ondelete="RESTRICT"), nullable=False
    )
    posts: Mapped[int] = mapped_column(Integer, nullable=False)
    amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    bucket: Mapped[str] = mapped_column(Text, nullable=False)
    check_done: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class AgentFinding(Base):
    __tablename__ = "agent_findings"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("plans.id", ondelete="CASCADE"), nullable=False
    )
    run_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    agent: Mapped[str] = mapped_column(Text, nullable=False)
    creator_code: Mapped[str | None] = mapped_column(
        Text, ForeignKey("creators.code", ondelete="SET NULL"), nullable=True
    )
    verdict: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_json: Mapped[list | dict] = mapped_column(JSONB, nullable=False, default=list)
    as_of_date: Mapped[date] = mapped_column(Date, nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)


class Approval(Base):
    __tablename__ = "approvals"

    plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("plans.id", ondelete="CASCADE"), primary_key=True
    )
    approved_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
