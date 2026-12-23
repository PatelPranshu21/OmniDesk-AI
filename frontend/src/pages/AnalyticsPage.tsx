import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  BarChart3,
  Building2,
  Clock,
  Download,
  Inbox,
  LogOut,
  MessageSquare,
  Plug,
  Users,
} from "lucide-react";
import { InstagramIcon, WhatsAppIcon } from "../components/ChannelIcons";
import { useAuth } from "../contexts/AuthContext";
import { useInboxWebSocket } from "../hooks/useInboxWebSocket";
import { apiGetAnalyticsOverview, getAnalyticsExportUrl } from "../lib/crmAnalyticsApi";

export default function AnalyticsPage() {
  const { user, activeOrg, logout } = useAuth();
  const navigate = useNavigate();
  const orgId = activeOrg?.id || "";
  const [days, setDays] = useState<number>(30);
  useInboxWebSocket(orgId || undefined);

  const { data, isLoading } = useQuery({
    queryKey: ["analytics", orgId, days],
    queryFn: () => apiGetAnalyticsOverview(orgId, days),
    enabled: Boolean(orgId),
    staleTime: 0,
    refetchOnMount: "always",
  });

  const handleLogout = async () => {
    await logout();
    navigate("/login", { replace: true });
  };

  const maxChannelMsgs = Math.max(
    1,
    ...(data?.channel_breakdown.map((c) => c.messages) || [1])
  );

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
              to="/customers"
              className="flex items-center gap-2 px-3 py-2 rounded-md text-slate-300 hover:bg-slate-900 hover:text-white"
            >
              <Users className="h-4 w-4" />
              Customers CRM
            </Link>
            <Link
              to="/analytics"
              className="flex items-center gap-2 px-3 py-2 rounded-md bg-slate-900 text-white font-medium"
            >
              <BarChart3 className="h-4 w-4 text-indigo-400" />
              Analytics
            </Link>
            <Link
              to="/integrations"
              className="flex items-center gap-2 px-3 py-2 rounded-md text-slate-300 hover:bg-slate-900 hover:text-white"
            >
              <Plug className="h-4 w-4" />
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

      <main className="flex-1 p-6 md:p-8 max-w-6xl space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2 className="text-2xl font-semibold tracking-tight text-slate-900">
              Analytics &amp; Reporting
            </h2>
            <p className="text-sm text-slate-500 mt-1">
              Live metrics computed directly from PostgreSQL for {activeOrg?.name}.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <select
              aria-label="Date range"
              value={days}
              onChange={(e) => setDays(Number(e.target.value))}
              className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium"
            >
              <option value={7}>Last 7 days</option>
              <option value={30}>Last 30 days</option>
              <option value={90}>Last 90 days</option>
              <option value={0}>All time</option>
            </select>
            {orgId && (
              <a
                href={getAnalyticsExportUrl(orgId, days)}
                className="inline-flex items-center gap-1.5 rounded-lg bg-slate-950 hover:bg-slate-800 text-white px-3.5 py-2 text-xs font-medium"
              >
                <Download className="h-3.5 w-3.5" />
                Export CSV
              </a>
            )}
          </div>
        </div>

        {isLoading || !data ? (
          <p className="text-sm text-slate-500">Loading analytics...</p>
        ) : (
          <>
            {/* KPI Grid */}
            <div className="grid grid-cols-2 lg:grid-cols-5 gap-4">
              <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
                <p className="text-xs text-slate-500">Total Conversations</p>
                <p className="text-2xl font-semibold mt-1">{data.total_conversations}</p>
              </div>
              <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
                <p className="text-xs text-slate-500">Unread</p>
                <p className="text-2xl font-semibold text-indigo-600 mt-1">
                  {data.unread_conversations}
                </p>
              </div>
              <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
                <p className="text-xs text-slate-500">Total Customers</p>
                <p className="text-2xl font-semibold mt-1">{data.total_customers}</p>
              </div>
              <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
                <p className="text-xs text-slate-500">Messages Today</p>
                <p className="text-2xl font-semibold mt-1">{data.messages_today}</p>
              </div>
              <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
                <p className="text-xs text-slate-500 flex items-center gap-1">
                  <Clock className="h-3.5 w-3.5" /> Avg First Response
                </p>
                <p className="text-2xl font-semibold mt-1">
                  {data.avg_first_response_seconds !== null
                    ? `${Math.round(data.avg_first_response_seconds)}s`
                    : "—"}
                </p>
              </div>
            </div>

            {/* Channel & Status Breakdown */}
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
              <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm space-y-4">
                <h3 className="text-sm font-semibold text-slate-900">
                  WhatsApp vs Instagram Volume
                </h3>
                <div className="space-y-3">
                  {data.channel_breakdown.map((ch) => (
                    <div key={ch.platform} className="space-y-1">
                      <div className="flex items-center justify-between text-xs">
                        <span
                          title={ch.platform === "whatsapp" ? "WhatsApp" : "Instagram"}
                          aria-label={ch.platform === "whatsapp" ? "WhatsApp" : "Instagram"}
                          className="inline-flex items-center"
                        >
                          {ch.platform === "whatsapp" ? (
                            <WhatsAppIcon className="h-6 w-6" />
                          ) : (
                            <InstagramIcon className="h-6 w-6" />
                          )}
                        </span>
                        <span className="text-slate-500">
                          {ch.conversations} convs • {ch.messages} msgs
                        </span>
                      </div>
                      <div className="h-2.5 rounded-full bg-slate-100 overflow-hidden">
                        <div
                          className={`h-full rounded-full ${
                            ch.platform === "whatsapp"
                              ? "bg-[#25D366]"
                              : "bg-gradient-to-r from-[#F58529] via-[#DD2A7B] to-[#8134AF]"
                          }`}
                          style={{ width: `${Math.round((ch.messages / maxChannelMsgs) * 100)}%` }}
                        />
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm space-y-4">
                <h3 className="text-sm font-semibold text-slate-900">Conversation Status</h3>
                <div className="grid grid-cols-3 gap-3 text-center">
                  <div className="rounded-lg bg-blue-50 border border-blue-100 p-3">
                    <p className="text-xs text-blue-700">Open</p>
                    <p className="text-xl font-semibold text-blue-900 mt-1">
                      {data.open_conversations}
                    </p>
                  </div>
                  <div className="rounded-lg bg-amber-50 border border-amber-100 p-3">
                    <p className="text-xs text-amber-700">Pending</p>
                    <p className="text-xl font-semibold text-amber-900 mt-1">
                      {data.pending_conversations}
                    </p>
                  </div>
                  <div className="rounded-lg bg-slate-100 border border-slate-200 p-3">
                    <p className="text-xs text-slate-600">Resolved</p>
                    <p className="text-xl font-semibold text-slate-900 mt-1">
                      {data.resolved_conversations}
                    </p>
                  </div>
                </div>
              </div>
            </div>

            {/* Agent Performance */}
            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <h3 className="text-sm font-semibold text-slate-900 mb-3">Agent Performance</h3>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="text-slate-500 border-b border-slate-100">
                    <tr>
                      <th className="py-2 font-medium">Agent</th>
                      <th className="py-2 font-medium">Role</th>
                      <th className="py-2 font-medium">Assigned</th>
                      <th className="py-2 font-medium">Resolved</th>
                      <th className="py-2 font-medium">Replies Sent</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {data.agent_performance.map((a) => (
                      <tr key={a.user_id}>
                        <td className="py-2.5 font-medium text-slate-900">{a.full_name}</td>
                        <td className="py-2.5 capitalize text-slate-600">{a.role}</td>
                        <td className="py-2.5">{a.assigned_conversations}</td>
                        <td className="py-2.5">{a.resolved_conversations}</td>
                        <td className="py-2.5">{a.outbound_messages}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </>
        )}
      </main>
    </div>
  );
}
