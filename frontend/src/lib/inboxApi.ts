import { apiClient } from "./api";
import type { AttachmentOut } from "./composerApi";

export type ConversationStatus = "open" | "pending" | "resolved";
export type ChannelPlatform = "whatsapp" | "instagram";

export interface TagOut {
  id: string;
  name: string;
  color: string;
}

export interface CustomerIdentityOut {
  id: string;
  platform: string;
  platform_user_id: string;
  platform_username: string | null;
  platform_display_name: string | null;
}

export interface CustomerOut {
  id: string;
  display_name: string;
  email: string | null;
  phone: string | null;
  avatar_url: string | null;
  last_interaction_at: string | null;
  created_at: string;
  identities: CustomerIdentityOut[];
}

export interface InternalNoteOut {
  id: string;
  conversation_id: string;
  author_user_id: string | null;
  author_name: string | null;
  content: string;
  created_at: string;
}

export interface MessageReactionOut {
  id: string;
  reactor_platform_id: string;
  reaction: string;
  emoji: string;
}

export interface MessageOut {
  id: string;
  conversation_id: string;
  channel_id: string;
  sender_user_id: string | null;
  sender_name: string | null;
  platform_message_id: string | null;
  direction: "inbound" | "outbound" | string;
  message_type: string;
  content: string;
  status: string;
  is_mock: boolean;
  is_edited?: boolean;
  edited_at?: string | null;
  is_deleted?: boolean;
  deleted_at?: string | null;
  story_mention_url?: string | null;
  sent_at: string;
  created_at: string;
  attachments?: AttachmentOut[];
  reactions?: MessageReactionOut[];
}

export interface ConversationSummaryOut {
  id: string;
  channel_id: string;
  platform: ChannelPlatform | string;
  channel_mode: string;
  customer_id: string;
  customer_name: string;
  customer_handle: string | null;
  customer_avatar_url: string | null;
  assigned_user_id: string | null;
  assigned_user_name: string | null;
  status: ConversationStatus | string;
  unread_count: number;
  last_message_preview: string | null;
  last_message_at: string | null;
  tags: TagOut[];
  created_at: string;
}

export interface ConversationDetailOut {
  conversation: ConversationSummaryOut;
  customer: CustomerOut;
  messages: MessageOut[];
  notes: InternalNoteOut[];
}

export interface PaginatedConversationsOut {
  items: ConversationSummaryOut[];
  total: number;
  limit: number;
  offset: number;
}

export async function apiListConversations(
  orgId: string,
  params: {
    platform?: string;
    status?: string;
    unread_only?: boolean;
    search?: string;
  }
): Promise<PaginatedConversationsOut> {
  const { data } = await apiClient.get<PaginatedConversationsOut>(
    `/organizations/${orgId}/conversations`,
    { params }
  );
  return data;
}

export async function apiGetConversationDetail(
  orgId: string,
  conversationId: string
): Promise<ConversationDetailOut> {
  const { data } = await apiClient.get<ConversationDetailOut>(
    `/organizations/${orgId}/conversations/${conversationId}`
  );
  return data;
}

export async function apiSendMessage(
  orgId: string,
  conversationId: string,
  content: string
): Promise<MessageOut> {
  const { data } = await apiClient.post<MessageOut>(
    `/organizations/${orgId}/conversations/${conversationId}/messages`,
    { content }
  );
  return data;
}

export async function apiUpdateConversationStatus(
  orgId: string,
  conversationId: string,
  status: ConversationStatus
): Promise<{ id: string; status: string }> {
  const { data } = await apiClient.patch(
    `/organizations/${orgId}/conversations/${conversationId}/status`,
    { status }
  );
  return data;
}

export async function apiUpdateConversationRead(
  orgId: string,
  conversationId: string,
  unread: boolean
): Promise<{ id: string; unread_count: number }> {
  const { data } = await apiClient.patch(
    `/organizations/${orgId}/conversations/${conversationId}/read`,
    { unread }
  );
  return data;
}

export async function apiAddNote(
  orgId: string,
  conversationId: string,
  content: string
): Promise<InternalNoteOut> {
  const { data } = await apiClient.post<InternalNoteOut>(
    `/organizations/${orgId}/conversations/${conversationId}/notes`,
    { content }
  );
  return data;
}

export async function apiAddTag(
  orgId: string,
  conversationId: string,
  name: string,
  color = "#6366f1"
): Promise<TagOut> {
  const { data } = await apiClient.post<TagOut>(
    `/organizations/${orgId}/conversations/${conversationId}/tags`,
    { name, color }
  );
  return data;
}

export async function apiRemoveTag(
  orgId: string,
  conversationId: string,
  tagId: string
): Promise<void> {
  await apiClient.delete(`/organizations/${orgId}/conversations/${conversationId}/tags/${tagId}`);
}

export async function apiSimulateInbound(
  orgId: string,
  payload: {
    platform: ChannelPlatform;
    customer_name: string;
    platform_user_id: string;
    platform_username?: string;
    phone?: string;
    content: string;
  }
): Promise<MessageOut> {
  const { data } = await apiClient.post<MessageOut>(
    `/organizations/${orgId}/mock/inbound`,
    payload
  );
  return data;
}

export async function apiSeedDemoInbox(orgId: string): Promise<{
  seeded: boolean;
  conversations_created: number;
  messages_created: number;
}> {
  const { data } = await apiClient.post(`/organizations/${orgId}/mock/seed`);
  return data;
}

export async function apiReactToMessage(
  orgId: string,
  messageId: string,
  payload: { action: "react" | "unreact"; reaction?: string; emoji?: string }
): Promise<MessageReactionOut[]> {
  const { data } = await apiClient.post<MessageReactionOut[]>(
    `/organizations/${orgId}/messages/${messageId}/reactions`,
    payload
  );
  return data;
}

export async function apiUpdateMessageStatus(
  orgId: string,
  messageId: string,
  status: "sent" | "delivered" | "read" | "failed"
): Promise<{ id: string; status: string }> {
  const { data } = await apiClient.patch(`/organizations/${orgId}/messages/${messageId}/status`, {
    status,
  });
  return data;
}
