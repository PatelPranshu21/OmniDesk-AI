import { apiClient } from "./api";

export interface IntegrationStatusOut {
  platform: "whatsapp" | "instagram" | string;
  display_name: string;
  mode: "mock" | "real" | string;
  status: string;
  meta_app_id: string | null;
  business_account_id: string | null;
  phone_number_id: string | null;
  instagram_account_id: string | null;
  instagram_username: string | null;
  token_expires_at: string | null;
  oauth_configured: boolean;
  has_access_token: boolean;
  has_app_secret: boolean;
  has_webhook_verify_token: boolean;
  last_webhook_at: string | null;
  webhook_path: string;
}

export interface IntegrationConfigUpdate {
  meta_app_id?: string;
  business_account_id?: string;
  phone_number_id?: string;
  instagram_account_id?: string;
  access_token?: string;
  app_secret?: string;
  webhook_verify_token?: string;
}

export async function apiListIntegrations(orgId: string): Promise<IntegrationStatusOut[]> {
  const { data } = await apiClient.get<IntegrationStatusOut[]>(
    `/organizations/${orgId}/integrations`
  );
  return data;
}

export async function apiUpdateIntegration(
  orgId: string,
  platform: string,
  payload: IntegrationConfigUpdate
): Promise<IntegrationStatusOut> {
  const { data } = await apiClient.put<IntegrationStatusOut>(
    `/organizations/${orgId}/integrations/${platform}`,
    payload
  );
  return data;
}

export async function apiDisconnectIntegration(
  orgId: string,
  platform: string
): Promise<IntegrationStatusOut> {
  const { data } = await apiClient.post<IntegrationStatusOut>(
    `/organizations/${orgId}/integrations/${platform}/disconnect`
  );
  return data;
}

export async function apiStartInstagramOAuth(
  orgId: string
): Promise<{ authorization_url: string }> {
  const { data } = await apiClient.get<{ authorization_url: string }>(
    `/organizations/${orgId}/integrations/instagram/oauth/start`
  );
  return data;
}
