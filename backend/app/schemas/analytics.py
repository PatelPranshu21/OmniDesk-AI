import uuid

from pydantic import BaseModel


class ChannelBreakdownItem(BaseModel):
    platform: str
    conversations: int
    messages: int


class DailyMessagePoint(BaseModel):
    date: str
    inbound: int
    outbound: int


class AgentPerformanceItem(BaseModel):
    user_id: uuid.UUID
    full_name: str
    email: str
    role: str
    assigned_conversations: int
    resolved_conversations: int
    outbound_messages: int


class AnalyticsOverviewOut(BaseModel):
    total_conversations: int
    unread_conversations: int
    open_conversations: int
    pending_conversations: int
    resolved_conversations: int
    total_customers: int
    total_messages: int
    messages_today: int
    inbound_messages: int
    outbound_messages: int
    avg_first_response_seconds: float | None = None
    channel_breakdown: list[ChannelBreakdownItem]
    messages_over_time: list[DailyMessagePoint]
    agent_performance: list[AgentPerformanceItem]
