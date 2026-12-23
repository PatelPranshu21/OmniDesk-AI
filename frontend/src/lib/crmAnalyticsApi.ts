import { apiClient } from "./api";
import type { CustomerIdentityOut, TagOut } from "./inboxApi";

export interface CustomerListItemOut {
  id: string;
  display_name: string;
  email: string | null;
  phone: string | null;
  identities: CustomerIdentityOut[];
  tags: TagOut[];
  conversation_count: number;
  last_interaction_at: string | null;
  created_at: string;
}

export interface PaginatedCustomersOut {
  items: CustomerListItemOut[];
  total: number;
  limit: number;
  offset: number;
}

export interface CustomerConversationItemOut {
  id: string;
  platform: string;
  status: string;
  unread_count: number;
  last_message_preview: string | null;
  last_message_at: string | null;
  created_at: string;
}

export interface CustomerDetailOut {
  customer: CustomerListItemOut;
  conversations: CustomerConversationItemOut[];
}

export interface AnalyticsOverviewOut {
  total_conversations: number;
  unread_conversations: number;
  open_conversations: number;
  pending_conversations: number;
  resolved_conversations: number;
  total_customers: number;
  total_messages: number;
  messages_today: number;
  inbound_messages: number;
  outbound_messages: number;
  avg_first_response_seconds: number | null;
  channel_breakdown: { platform: string; conversations: number; messages: number }[];
  messages_over_time: { date: string; inbound: number; outbound: number }[];
  agent_performance: {
    user_id: string;
    full_name: string;
    email: string;
    role: string;
    assigned_conversations: number;
    resolved_conversations: number;
    outbound_messages: number;
  }[];
}

export async function apiListCustomers(
  orgId: string,
  params: { search?: string; platform?: string; tag?: string }
): Promise<PaginatedCustomersOut> {
  const { data } = await apiClient.get<PaginatedCustomersOut>(
    `/organizations/${orgId}/customers`,
    { params }
  );
  return data;
}

export async function apiGetCustomerDetail(
  orgId: string,
  customerId: string
): Promise<CustomerDetailOut> {
  const { data } = await apiClient.get<CustomerDetailOut>(
    `/organizations/${orgId}/customers/${customerId}`
  );
  return data;
}

export async function apiUpdateCustomer(
  orgId: string,
  customerId: string,
  payload: { display_name?: string; email?: string; phone?: string }
): Promise<CustomerDetailOut> {
  const { data } = await apiClient.patch<CustomerDetailOut>(
    `/organizations/${orgId}/customers/${customerId}`,
    payload
  );
  return data;
}

export async function apiGetAnalyticsOverview(
  orgId: string,
  days: number
): Promise<AnalyticsOverviewOut> {
  const { data } = await apiClient.get<AnalyticsOverviewOut>(
    `/organizations/${orgId}/analytics/overview`,
    { params: { days } }
  );
  return data;
}

export function getAnalyticsExportUrl(orgId: string, days: number): string {
  const base = import.meta.env.VITE_API_BASE_URL || "http://localhost:8001/api/v1";
  return `${base}/organizations/${orgId}/analytics/export.csv?days=${days}`;
}
