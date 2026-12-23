import axios from "axios";

export const apiClient = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || "http://localhost:8001/api/v1",
  headers: {
    "Content-Type": "application/json",
  },
  withCredentials: true,
});

let isRefreshing = false;

apiClient.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalRequest = error.config;
    const status = error.response?.status;
    const url: string = originalRequest?.url || "";

    if (
      status === 401 &&
      !originalRequest?._retry &&
      !url.includes("/auth/login") &&
      !url.includes("/auth/register") &&
      !url.includes("/auth/refresh") &&
      !isRefreshing
    ) {
      originalRequest._retry = true;
      isRefreshing = true;
      try {
        await apiClient.post("/auth/refresh");
        isRefreshing = false;
        return apiClient(originalRequest);
      } catch {
        isRefreshing = false;
      }
    }
    return Promise.reject(error);
  }
);

export interface HealthResponse {
  status: string;
  app_name: string;
  environment: string;
  integration_mode: string;
  database: string;
  timestamp: string;
}

export interface User {
  id: string;
  email: string;
  full_name: string;
  is_active: boolean;
  last_login_at: string | null;
  created_at: string;
}

export interface OrganizationSummary {
  id: string;
  name: string;
  slug: string;
  timezone: string;
  role: "owner" | "admin" | "agent" | string;
}

export interface AuthMeResponse {
  user: User;
  organizations: OrganizationSummary[];
}

export interface OrganizationMember {
  id: string;
  user_id: string;
  email: string;
  full_name: string;
  role: "owner" | "admin" | "agent";
  is_active: boolean;
  created_at: string;
}

export async function fetchHealth(): Promise<HealthResponse> {
  const { data } = await apiClient.get<HealthResponse>("/health");
  return data;
}

export async function apiGetMe(): Promise<AuthMeResponse> {
  const { data } = await apiClient.get<AuthMeResponse>("/auth/me");
  return data;
}

export async function apiLogin(payload: {
  email: string;
  password: string;
}): Promise<AuthMeResponse> {
  const { data } = await apiClient.post<AuthMeResponse>("/auth/login", payload);
  return data;
}

export async function apiRegister(payload: {
  email: string;
  full_name: string;
  password: string;
  organization_name?: string;
}): Promise<AuthMeResponse> {
  const { data } = await apiClient.post<AuthMeResponse>("/auth/register", payload);
  return data;
}

export async function apiLogout(): Promise<void> {
  await apiClient.post("/auth/logout");
}

export async function apiForgotPassword(email: string): Promise<{
  message: string;
  email_delivery_configured: boolean;
}> {
  const { data } = await apiClient.post("/auth/forgot-password", { email });
  return data;
}

export async function apiCreateOrganization(payload: {
  name: string;
  slug?: string;
  timezone?: string;
}): Promise<OrganizationSummary> {
  const { data } = await apiClient.post<OrganizationSummary>("/organizations", payload);
  return data;
}

export async function apiListMembers(orgId: string): Promise<OrganizationMember[]> {
  const { data } = await apiClient.get<OrganizationMember[]>(`/organizations/${orgId}/members`);
  return data;
}

export async function apiAddMember(
  orgId: string,
  payload: { email: string; role: "owner" | "admin" | "agent" }
): Promise<OrganizationMember> {
  const { data } = await apiClient.post<OrganizationMember>(
    `/organizations/${orgId}/members`,
    payload
  );
  return data;
}

export async function apiUpdateMemberRole(
  orgId: string,
  memberId: string,
  role: "owner" | "admin" | "agent"
): Promise<OrganizationMember> {
  const { data } = await apiClient.patch<OrganizationMember>(
    `/organizations/${orgId}/members/${memberId}`,
    { role }
  );
  return data;
}
