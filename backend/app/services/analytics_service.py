import csv
import io
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.channel import Channel
from app.models.conversation import Conversation
from app.models.customer import Customer
from app.models.message import Message
from app.models.organization import OrganizationMember
from app.models.user import User
from app.schemas.analytics import (
    AgentPerformanceItem,
    AnalyticsOverviewOut,
    ChannelBreakdownItem,
    DailyMessagePoint,
)


def get_analytics_overview(
    db: Session,
    org_id: uuid.UUID,
    days: int | None = 30,
) -> AnalyticsOverviewOut:
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=days) if days and days > 0 else None
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

    conv_base = select(Conversation).where(Conversation.organization_id == org_id)
    msg_base = select(Message).where(Message.organization_id == org_id)
    if cutoff:
        conv_base = conv_base.where(
            or_(Conversation.created_at >= cutoff, Conversation.updated_at >= cutoff)
        )
        msg_base = msg_base.where(Message.sent_at >= cutoff)

    convs = db.scalars(conv_base.distinct()).all()
    msgs = db.scalars(msg_base.distinct()).all()

    total_conversations = len(convs)
    unread_conversations = sum(1 for c in convs if c.unread_count > 0)
    open_conversations = sum(1 for c in convs if c.status == "open")
    pending_conversations = sum(1 for c in convs if c.status == "pending")
    resolved_conversations = sum(1 for c in convs if c.status == "resolved")

    response_deltas = [
        (c.first_response_at - c.created_at).total_seconds()
        for c in convs
        if c.first_response_at is not None and c.first_response_at >= c.created_at
    ]
    avg_first_response = (
        round(sum(response_deltas) / len(response_deltas), 1) if response_deltas else None
    )

    total_customers = (
        db.scalar(select(func.count(Customer.id)).where(Customer.organization_id == org_id)) or 0
    )

    total_messages = len(msgs)
    messages_today = sum(1 for m in msgs if m.sent_at >= today_start)
    inbound_messages = sum(1 for m in msgs if m.direction == "inbound")
    outbound_messages = sum(1 for m in msgs if m.direction == "outbound")

    # Channel breakdown
    channels = {
        ch.id: ch.platform
        for ch in db.scalars(select(Channel).where(Channel.organization_id == org_id)).all()
    }
    ch_conv_counts: dict[str, int] = {"whatsapp": 0, "instagram": 0}
    ch_msg_counts: dict[str, int] = {"whatsapp": 0, "instagram": 0}
    for c in convs:
        plat = channels.get(c.channel_id, "other")
        ch_conv_counts[plat] = ch_conv_counts.get(plat, 0) + 1
    for m in msgs:
        plat = channels.get(m.channel_id, "other")
        ch_msg_counts[plat] = ch_msg_counts.get(plat, 0) + 1

    channel_breakdown = [
        ChannelBreakdownItem(
            platform=plat,
            conversations=ch_conv_counts.get(plat, 0),
            messages=ch_msg_counts.get(plat, 0),
        )
        for plat in ("whatsapp", "instagram")
    ]

    # Daily messages over time
    daily_map: dict[str, dict[str, int]] = {}
    for m in msgs:
        day_key = m.sent_at.astimezone(timezone.utc).strftime("%Y-%m-%d")
        bucket = daily_map.setdefault(day_key, {"inbound": 0, "outbound": 0})
        if m.direction == "inbound":
            bucket["inbound"] += 1
        else:
            bucket["outbound"] += 1

    messages_over_time = [
        DailyMessagePoint(date=day, inbound=vals["inbound"], outbound=vals["outbound"])
        for day, vals in sorted(daily_map.items())
    ]

    # Agent performance
    member_rows = db.execute(
        select(OrganizationMember, User)
        .join(User, User.id == OrganizationMember.user_id)
        .where(
            OrganizationMember.organization_id == org_id,
            OrganizationMember.is_active.is_(True),
        )
    ).all()

    agent_performance = []
    for member, user in member_rows:
        assigned = [c for c in convs if c.assigned_user_id == user.id]
        resolved = [c for c in assigned if c.status == "resolved"]
        sent_count = sum(1 for m in msgs if m.direction == "outbound" and m.sender_user_id == user.id)
        agent_performance.append(
            AgentPerformanceItem(
                user_id=user.id,
                full_name=user.full_name,
                email=user.email,
                role=member.role,
                assigned_conversations=len(assigned),
                resolved_conversations=len(resolved),
                outbound_messages=sent_count,
            )
        )

    return AnalyticsOverviewOut(
        total_conversations=total_conversations,
        unread_conversations=unread_conversations,
        open_conversations=open_conversations,
        pending_conversations=pending_conversations,
        resolved_conversations=resolved_conversations,
        total_customers=total_customers,
        total_messages=total_messages,
        messages_today=messages_today,
        inbound_messages=inbound_messages,
        outbound_messages=outbound_messages,
        avg_first_response_seconds=avg_first_response,
        channel_breakdown=channel_breakdown,
        messages_over_time=messages_over_time,
        agent_performance=agent_performance,
    )


def export_analytics_csv(db: Session, org_id: uuid.UUID, days: int | None = 30) -> str:
    data = get_analytics_overview(db, org_id, days=days)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Metric", "Value"])
    writer.writerow(["Total Conversations", data.total_conversations])
    writer.writerow(["Unread Conversations", data.unread_conversations])
    writer.writerow(["Open Conversations", data.open_conversations])
    writer.writerow(["Pending Conversations", data.pending_conversations])
    writer.writerow(["Resolved Conversations", data.resolved_conversations])
    writer.writerow(["Total Customers", data.total_customers])
    writer.writerow(["Total Messages", data.total_messages])
    writer.writerow(["Messages Today", data.messages_today])
    writer.writerow(["Inbound Messages", data.inbound_messages])
    writer.writerow(["Outbound Messages", data.outbound_messages])
    writer.writerow(
        [
            "Avg First Response (seconds)",
            data.avg_first_response_seconds if data.avg_first_response_seconds is not None else "N/A",
        ]
    )
    writer.writerow([])
    writer.writerow(["Channel", "Conversations", "Messages"])
    for ch in data.channel_breakdown:
        writer.writerow([ch.platform, ch.conversations, ch.messages])
    writer.writerow([])
    writer.writerow(["Date", "Inbound", "Outbound"])
    for pt in data.messages_over_time:
        writer.writerow([pt.date, pt.inbound, pt.outbound])
    return buf.getvalue()
