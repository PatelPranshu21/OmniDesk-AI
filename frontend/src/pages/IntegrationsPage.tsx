import { useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import axios from "axios";
import {
  AlertCircle,
  Building2,
  CheckCircle2,
  ExternalLink,
  Inbox,
  LogOut,
  MessageSquare,
  Plug,
  ShieldCheck,
  Unplug,
} from "lucide-react";
import { InstagramIcon, WhatsAppIcon } from "../components/ChannelIcons";
import { useAuth } from "../contexts/AuthContext";
import {
  apiDisconnectIntegration,
  apiListIntegrations,
  apiStartInstagramOAuth,
  apiUpdateIntegration,
  type IntegrationStatusOut,
} from "../lib/integrationsApi";

function IntegrationCard({
  integration,
  orgId,
  canEdit,
  onUpdated,
}: {
  integration: IntegrationStatusOut;
  orgId: string;
  canEdit: boolean;
  onUpdated: () => void;
}) {
  const isWhatsApp = integration.platform === "whatsapp";
  const [metaAppId, setMetaAppId] = useState(integration.meta_app_id || "");
  const [businessId, setBusinessId] = useState(integration.business_account_id || "");
  const [phoneId, setPhoneId] = useState(integration.phone_number_id || "");
  const [igAccountId, setIgAccountId] = useState(integration.instagram_account_id || "");
  const [accessToken, setAccessToken] = useState("");
  const [appSecret, setAppSecret] = useState("");
  const [verifyToken, setVerifyToken] = useState("");
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const handleConnectInstagram = async () => {
    setErrorMsg(null);
    setMessage(null);
    setSaving(true);
    try {
      const { authorization_url } = await apiStartInstagramOAuth(orgId);
      window.location.href = authorization_url;
    } catch (err) {
      if (axios.isAxiosError(err)) {
        setErrorMsg(err.response?.data?.detail || "Could not start Instagram OAuth flow.");
      } else {
        setErrorMsg("Could not start Instagram OAuth flow.");
      }
      setSaving(false);
    }
  };

  const handleSave = async (e: FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setMessage(null);
    try {
      await apiUpdateIntegration(orgId, integration.platform, {
        meta_app_id: metaAppId || undefined,
        business_account_id: isWhatsApp ? businessId || undefined : undefined,
        phone_number_id: isWhatsApp ? phoneId || undefined : undefined,
        instagram_account_id: !isWhatsApp ? igAccountId || undefined : undefined,
        access_token: accessToken || undefined,
        app_secret: appSecret || undefined,
        webhook_verify_token: verifyToken || undefined,
      });
      setAccessToken("");
      setAppSecret("");
      setVerifyToken("");
      setMessage("Configuration saved securely on the backend.");
      onUpdated();
    } finally {
      setSaving(false);
    }
  };

  const handleDisconnect = async () => {
    setSaving(true);
    setMessage(null);
    try {
      await apiDisconnectIntegration(orgId, integration.platform);
      setMessage("Stored credentials cleared.");
      onUpdated();
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-center gap-3">
          <div
            title={isWhatsApp ? "WhatsApp" : "Instagram"}
            aria-label={isWhatsApp ? "WhatsApp" : "Instagram"}
            className={`h-10 w-10 rounded-lg flex items-center justify-center ${
              isWhatsApp ? "bg-emerald-50" : "bg-fuchsia-50"
            }`}
          >
            {isWhatsApp ? (
              <WhatsAppIcon className="h-6 w-6" />
            ) : (
              <InstagramIcon className="h-6 w-6" />
            )}
          </div>
          <div>
            <h3 className="font-semibold text-slate-900">
              {isWhatsApp ? "WhatsApp Business Cloud API" : "Instagram Messaging API"}
            </h3>
            <p className="text-xs text-slate-500">
              {isWhatsApp
                ? "Official Meta WhatsApp Business Platform Cloud API only"
                : "Official Meta Instagram Messaging API (Eligible Professional accounts only)"}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          {!isWhatsApp && canEdit && (
            <button
              type="button"
              onClick={handleConnectInstagram}
              disabled={saving}
              className="inline-flex items-center gap-1.5 rounded-lg bg-gradient-to-r from-[#F58529] via-[#DD2A7B] to-[#8134AF] hover:opacity-95 disabled:opacity-50 text-white px-3 py-1.5 text-xs font-medium shadow-xs cursor-pointer"
            >
              <ExternalLink className="h-3.5 w-3.5" />
              {integration.has_access_token ? "Reconnect Instagram" : "Connect Instagram"}
            </button>
          )}
          <span className="inline-flex items-center gap-1.5 rounded-full bg-slate-100 border border-slate-200 text-slate-700 px-2.5 py-1 text-xs font-medium">
            {integration.has_access_token
              ? integration.instagram_username
                ? `@${integration.instagram_username}`
                : "Credentials Stored"
              : "Not Connected"}
          </span>
        </div>
      </div>

      {errorMsg && (
        <div className="flex items-center gap-2 rounded-lg bg-rose-50 border border-rose-200 px-3 py-2 text-xs text-rose-800">
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{errorMsg}</span>
        </div>
      )}

      <div className="rounded-lg bg-slate-50 border border-slate-100 p-3.5 text-xs space-y-1.5">
        <div className="flex items-center justify-between">
          <span className="text-slate-500">Webhook Endpoint</span>
          <code className="font-mono text-slate-800">{integration.webhook_path}</code>
        </div>
        <div className="flex items-center justify-between">
          <span className="text-slate-500">Last Webhook Event</span>
          <span className="text-slate-700">
            {integration.last_webhook_at
              ? new Date(integration.last_webhook_at).toLocaleString()
              : "None recorded yet"}
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-2 pt-1">
          <span className="inline-flex items-center gap-1 text-[11px] text-slate-600">
            <ShieldCheck className="h-3.5 w-3.5 text-indigo-600" />
            Access Token: {integration.has_access_token ? "Stored (encrypted)" : "Not set"}
          </span>
          <span className="text-slate-300">•</span>
          <span className="text-[11px] text-slate-600">
            App Secret: {integration.has_app_secret ? "Stored (encrypted)" : "Not set"}
          </span>
        </div>
      </div>

      {message && (
        <div className="flex items-center gap-2 rounded-lg bg-emerald-50 border border-emerald-200 px-3 py-2 text-xs text-emerald-800">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span>{message}</span>
        </div>
      )}

      {canEdit && (
        <form onSubmit={handleSave} className="space-y-3 text-sm">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Meta App ID</label>
              <input
                type="text"
                value={metaAppId}
                onChange={(e) => setMetaAppId(e.target.value)}
                placeholder="e.g. 123456789012345"
                className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
              />
            </div>
            {isWhatsApp ? (
              <>
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">
                    WhatsApp Business Account ID
                  </label>
                  <input
                    type="text"
                    value={businessId}
                    onChange={(e) => setBusinessId(e.target.value)}
                    placeholder="WABA ID"
                    className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">
                    Phone Number ID
                  </label>
                  <input
                    type="text"
                    value={phoneId}
                    onChange={(e) => setPhoneId(e.target.value)}
                    placeholder="Phone Number ID"
                    className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
                  />
                </div>
              </>
            ) : (
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">
                  Instagram Professional Account ID
                </label>
                <input
                  type="text"
                  value={igAccountId}
                  onChange={(e) => setIgAccountId(e.target.value)}
                  placeholder="IG Professional Account ID"
                  className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
                />
              </div>
            )}
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">
                Meta App Secret (write-only)
              </label>
              <input
                type="password"
                value={appSecret}
                onChange={(e) => setAppSecret(e.target.value)}
                placeholder={integration.has_app_secret ? "•••••••• (stored)" : "Enter app secret"}
                className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">
                Access Token (write-only)
              </label>
              <input
                type="password"
                value={accessToken}
                onChange={(e) => setAccessToken(e.target.value)}
                placeholder={
                  integration.has_access_token ? "•••••••• (stored)" : "Enter access token"
                }
                className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">
                Webhook Verify Token (write-only)
              </label>
              <input
                type="password"
                value={verifyToken}
                onChange={(e) => setVerifyToken(e.target.value)}
                placeholder={
                  integration.has_webhook_verify_token ? "•••••••• (stored)" : "Enter verify token"
                }
                className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
              />
            </div>
          </div>

          <div className="flex items-center justify-between pt-2">
            <button
              type="button"
              onClick={handleDisconnect}
              disabled={saving}
              className="inline-flex items-center gap-1.5 rounded-lg border border-rose-200 text-rose-700 hover:bg-rose-50 px-3 py-1.5 text-xs font-medium cursor-pointer"
            >
              <Unplug className="h-3.5 w-3.5" />
              Clear Credentials
            </button>
            <button
              type="submit"
              disabled={saving}
              className="rounded-lg bg-slate-950 hover:bg-slate-800 text-white px-4 py-1.5 text-xs font-medium cursor-pointer"
            >
              {saving ? "Saving..." : "Save Configuration"}
            </button>
          </div>
        </form>
      )}
    </div>
  );
}

export default function IntegrationsPage() {
  const { user, activeOrg, logout } = useAuth();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const queryClient = useQueryClient();

  const oauthStatus = searchParams.get("instagram");
  const oauthUsername = searchParams.get("username");
  const oauthReason = searchParams.get("reason");

  const orgId = activeOrg?.id || "";
  const canEdit = activeOrg?.role === "owner" || activeOrg?.role === "admin";

  const { data: integrations = [], isLoading } = useQuery({
    queryKey: ["integrations", orgId],
    queryFn: () => apiListIntegrations(orgId),
    enabled: Boolean(orgId),
  });

  const handleLogout = async () => {
    await logout();
    navigate("/login", { replace: true });
  };

  return (
    <div className="min-h-screen flex bg-slate-50 text-slate-900">
      <aside className="hidden md:flex w-64 flex-col justify-between bg-slate-950 text-slate-100 border-r border-slate-800 p-5">
        <div>
          <div className="flex items-center gap-2.5 pb-5 border-b border-slate-800">
            <div className="h-9 w-9 rounded-lg bg-indigo-600 flex items-center justify-center">
              <MessageSquare className="h-5 w-5 text-white" />
            </div>
            <div>
              <h1 className="font-semibold text-base tracking-tight">OmniDesk</h1>
              <p className="text-xs text-slate-400 truncate max-w-[150px]">{activeOrg?.name}</p>
            </div>
          </div>

          <nav className="mt-6 space-y-1 text-sm">
            <Link
              to="/dashboard"
              className="block px-3 py-2 rounded-md text-slate-300 hover:bg-slate-900 hover:text-white"
            >
              Overview &amp; Team
            </Link>
            <Link
              to="/inbox"
              className="flex items-center gap-2 px-3 py-2 rounded-md text-slate-300 hover:bg-slate-900 hover:text-white"
            >
              <Inbox className="h-4 w-4" />
              Unified Inbox
            </Link>
            <Link
              to="/integrations"
              className="flex items-center gap-2 px-3 py-2 rounded-md bg-slate-900 text-white font-medium"
            >
              <Plug className="h-4 w-4 text-indigo-400" />
              Integrations
            </Link>
          </nav>
        </div>

        <div className="pt-4 border-t border-slate-800 space-y-2">
          <Link
            to="/workspaces"
            className="flex items-center gap-2 px-3 py-2 rounded-md text-xs font-medium text-slate-300 hover:bg-slate-900"
          >
            <Building2 className="h-4 w-4" />
            Switch workspace
          </Link>
          <div className="px-3 py-1.5">
            <p className="text-xs font-medium text-white truncate">{user?.full_name}</p>
            <p className="text-xs text-slate-400 truncate">{user?.email}</p>
          </div>
          <button
            onClick={handleLogout}
            className="w-full flex items-center gap-2 px-3 py-2 rounded-md text-xs font-medium text-rose-300 hover:bg-slate-900 cursor-pointer"
          >
            <LogOut className="h-4 w-4" />
            Sign out
          </button>
        </div>
      </aside>

      <main className="flex-1 p-6 md:p-10 max-w-4xl space-y-6">
        <div>
          <h2 className="text-2xl font-semibold tracking-tight text-slate-900">
            Channel Integrations
          </h2>
          <p className="text-sm text-slate-500 mt-1">
            Configure official Meta WhatsApp Cloud API and Instagram Messaging credentials. Secrets
            are encrypted on the backend and never returned to the browser.
          </p>
        </div>

        {oauthStatus === "connected" && (
          <div className="flex items-center justify-between gap-3 rounded-xl bg-emerald-50 border border-emerald-200 px-4 py-3 text-sm text-emerald-800">
            <div className="flex items-center gap-2">
              <CheckCircle2 className="h-4 w-4 shrink-0" />
              <span>
                Instagram account{" "}
                {oauthUsername ? <strong>@{oauthUsername}</strong> : ""} connected successfully.
              </span>
            </div>
            <button
              type="button"
              onClick={() => setSearchParams({})}
              className="text-xs underline cursor-pointer"
            >
              Dismiss
            </button>
          </div>
        )}

        {(oauthStatus === "cancelled" || oauthStatus === "error") && (
          <div className="flex items-center justify-between gap-3 rounded-xl bg-amber-50 border border-amber-200 px-4 py-3 text-sm text-amber-900">
            <div className="flex items-center gap-2">
              <AlertCircle className="h-4 w-4 shrink-0" />
              <span>
                Instagram connection was not completed
                {oauthReason ? `: ${oauthReason}` : "."}
              </span>
            </div>
            <button
              type="button"
              onClick={() => setSearchParams({})}
              className="text-xs underline cursor-pointer"
            >
              Dismiss
            </button>
          </div>
        )}

        {isLoading ? (
          <p className="text-sm text-slate-500">Loading integrations...</p>
        ) : (
          <div className="space-y-6">
            {integrations.map((item) => (
              <IntegrationCard
                key={item.platform}
                integration={item}
                orgId={orgId}
                canEdit={canEdit}
                onUpdated={() =>
                  queryClient.invalidateQueries({ queryKey: ["integrations", orgId] })
                }
              />
            ))}
          </div>
        )}
      </main>
    </div>
  );
}
