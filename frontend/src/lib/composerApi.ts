import { apiClient } from "./api";

export interface QuickReplyOut {
  id: string;
  shortcut: string;
  title: string;
  content: string;
  created_at: string;
}

export interface MessageTemplateOut {
  id: string;
  name: string;
  category: string;
  content: string;
  created_at: string;
}

export interface AttachmentOut {
  id: string;
  file_name: string;
  mime_type: string;
  file_size_bytes: number;
}

export async function apiListQuickReplies(orgId: string): Promise<QuickReplyOut[]> {
  const { data } = await apiClient.get<QuickReplyOut[]>(`/organizations/${orgId}/quick-replies`);
  return data;
}

export async function apiCreateQuickReply(
  orgId: string,
  payload: { shortcut: string; title: string; content: string }
): Promise<QuickReplyOut> {
  const { data } = await apiClient.post<QuickReplyOut>(
    `/organizations/${orgId}/quick-replies`,
    payload
  );
  return data;
}

export async function apiDeleteQuickReply(orgId: string, replyId: string): Promise<void> {
  await apiClient.delete(`/organizations/${orgId}/quick-replies/${replyId}`);
}

export async function apiListTemplates(orgId: string): Promise<MessageTemplateOut[]> {
  const { data } = await apiClient.get<MessageTemplateOut[]>(`/organizations/${orgId}/templates`);
  return data;
}

export async function apiCreateTemplate(
  orgId: string,
  payload: { name: string; category: string; content: string }
): Promise<MessageTemplateOut> {
  const { data } = await apiClient.post<MessageTemplateOut>(
    `/organizations/${orgId}/templates`,
    payload
  );
  return data;
}

export async function apiDeleteTemplate(orgId: string, templateId: string): Promise<void> {
  await apiClient.delete(`/organizations/${orgId}/templates/${templateId}`);
}

export async function apiUploadAttachment(
  orgId: string,
  messageId: string,
  file: File
): Promise<AttachmentOut> {
  const formData = new FormData();
  formData.append("file", file);
  const { data } = await apiClient.post<AttachmentOut>(
    `/organizations/${orgId}/messages/${messageId}/attachments`,
    formData,
    { headers: { "Content-Type": "multipart/form-data" } }
  );
  return data;
}

export function getAttachmentDownloadUrl(orgId: string, attachmentId: string): string {
  const base = import.meta.env.VITE_API_BASE_URL || "http://localhost:8001/api/v1";
  return `${base}/organizations/${orgId}/attachments/${attachmentId}`;
}
