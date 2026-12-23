import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import {
  apiGetMe,
  apiLogin,
  apiLogout,
  apiRegister,
  type AuthMeResponse,
  type OrganizationSummary,
  type User,
} from "../lib/api";

interface AuthContextValue {
  user: User | null;
  organizations: OrganizationSummary[];
  activeOrg: OrganizationSummary | null;
  isLoading: boolean;
  login: (email: string, password: string) => Promise<AuthMeResponse>;
  register: (payload: {
    email: string;
    full_name: string;
    password: string;
    organization_name?: string;
  }) => Promise<AuthMeResponse>;
  logout: () => Promise<void>;
  selectOrg: (orgId: string) => void;
  refreshMe: () => Promise<void>;
}

const ACTIVE_ORG_STORAGE_KEY = "omnidesk_active_org_id";

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [organizations, setOrganizations] = useState<OrganizationSummary[]>([]);
  const [activeOrgId, setActiveOrgId] = useState<string | null>(() =>
    sessionStorage.getItem(ACTIVE_ORG_STORAGE_KEY)
  );
  const [isLoading, setIsLoading] = useState(true);

  const applyAuthResponse = useCallback((data: AuthMeResponse) => {
    setUser(data.user);
    setOrganizations(data.organizations);
    setActiveOrgId((prev) => {
      if (prev && data.organizations.some((o) => o.id === prev)) {
        return prev;
      }
      const firstId = data.organizations[0]?.id ?? null;
      if (firstId) {
        sessionStorage.setItem(ACTIVE_ORG_STORAGE_KEY, firstId);
      } else {
        sessionStorage.removeItem(ACTIVE_ORG_STORAGE_KEY);
      }
      return firstId;
    });
  }, []);

  const refreshMe = useCallback(async () => {
    try {
      const data = await apiGetMe();
      applyAuthResponse(data);
    } catch {
      setUser(null);
      setOrganizations([]);
      setActiveOrgId(null);
      sessionStorage.removeItem(ACTIVE_ORG_STORAGE_KEY);
    }
  }, [applyAuthResponse]);

  useEffect(() => {
    let mounted = true;
    (async () => {
      await refreshMe();
      if (mounted) {
        setIsLoading(false);
      }
    })();
    return () => {
      mounted = false;
    };
  }, [refreshMe]);

  const login = async (email: string, password: string) => {
    const data = await apiLogin({ email, password });
    applyAuthResponse(data);
    return data;
  };

  const register = async (payload: {
    email: string;
    full_name: string;
    password: string;
    organization_name?: string;
  }) => {
    const data = await apiRegister(payload);
    applyAuthResponse(data);
    return data;
  };

  const logout = async () => {
    try {
      await apiLogout();
    } finally {
      setUser(null);
      setOrganizations([]);
      setActiveOrgId(null);
      sessionStorage.removeItem(ACTIVE_ORG_STORAGE_KEY);
    }
  };

  const selectOrg = (orgId: string) => {
    setActiveOrgId(orgId);
    sessionStorage.setItem(ACTIVE_ORG_STORAGE_KEY, orgId);
  };

  const activeOrg = organizations.find((o) => o.id === activeOrgId) ?? null;

  return (
    <AuthContext.Provider
      value={{
        user,
        organizations,
        activeOrg,
        isLoading,
        login,
        register,
        logout,
        selectOrg,
        refreshMe,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used within AuthProvider");
  }
  return ctx;
}
