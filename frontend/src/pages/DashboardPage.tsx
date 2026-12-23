import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  Building2,
  CheckCircle2,
  Database,
  LogOut,
  MessageSquare,
  Shield,
  UserPlus,
  Users,
} from "lucide-react";
import axios from "axios";
import { useAuth } from "../contexts/AuthContext";
import {
  apiAddMember,
  apiListMembers,
  apiUpdateMemberRole,
  fetchHealth,
} from "../lib/api";

export default function DashboardPage() {
  const { user, activeOrg, logout } = useAuth();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [memberEmail, setMemberEmail] = useState("");
  const [memberRole, setMemberRole] = useState<"owner" | "admin" | "agent">("agent");
  const [memberError, setMemberError] = useState<string | null>(null);
  const [addingMember, setAddingMember] = useState(false);

  const { data: health } = useQuery({
    queryKey: ["health"],
    queryFn: fetchHealth,
  });

  const { data: members = [], isLoading: membersLoading } = useQuery({
    queryKey: ["org-members", activeOrg?.id],
    queryFn: () => apiListMembers(activeOrg!.id),
    enabled: Boolean(activeOrg?.id),
  });

  const canAddMembers = activeOrg?.role === "owner" || activeOrg?.role === "admin";
  const isOwner = activeOrg?.role === "owner";

  const handleAddMember = async (e: FormEvent) => {
    e.preventDefault();
    if (!activeOrg) return;
    setMemberError(null);
    setAddingMember(true);
    try {
      await apiAddMember(activeOrg.id, { email: memberEmail, role: memberRole });
      setMemberEmail("");
      queryClient.invalidateQueries({ queryKey: ["org-members", activeOrg.id] });
    } catch (err) {
      if (axios.isAxiosError(err)) {
        setMemberError(err.response?.data?.detail || "Could not add member");
      } else {
        setMemberError("Could not add member");
      }
    } finally {
      setAddingMember(false);
    }
  };

  const handleRoleChange = async (memberId: string, role: "owner" | "admin" | "agent") => {
    if (!activeOrg) return;
    setMemberError(null);
    try {
      await apiUpdateMemberRole(activeOrg.id, memberId, role);
      queryClient.invalidateQueries({ queryKey: ["org-members", activeOrg.id] });
    } catch (err) {
      if (axios.isAxiosError(err)) {
        setMemberError(err.response?.data?.detail || "Could not update role");
      }
    }
  };

  const handleLogout = async () => {
    await logout();
    navigate("/login", { replace: true });
  };

  return (
    <div className="min-h-screen flex bg-slate-50 text-slate-900">
      {/* Dark Sidebar */}
      <aside className="hidden md:flex w-64 flex-col justify-between bg-slate-950 text-slate-100 border-r border-slate-800 p-5">
        <div>
          <div className="flex items-center gap-2.5 pb-5 border-b border-slate-800">
            <div className="h-9 w-9 rounded-lg bg-indigo-600 flex items-center justify-center">
              <MessageSquare className="h-5 w-5 text-white" />
            </div>
            <div>
              <h1 className="font-semibold text-base tracking-tight">OmniDesk</h1>
              <p className="text-xs text-slate-400 truncate max-w-[150px]">
                {activeOrg?.name}
              </p>
            </div>
          </div>

          <nav className="mt-6 space-y-1 text-sm">
            <div className="px-3 py-2 rounded-md bg-slate-900 text-white font-medium">
              Overview &amp; Team
            </div>
            <Link
              to="/inbox"
              className="block px-3 py-2 rounded-md text-slate-300 hover:bg-slate-900 hover:text-white"
            >
              Unified Inbox
            </Link>
            <Link
              to="/customers"
              className="block px-3 py-2 rounded-md text-slate-300 hover:bg-slate-900 hover:text-white"
            >
              Customers CRM
            </Link>
            <Link
              to="/analytics"
              className="block px-3 py-2 rounded-md text-slate-300 hover:bg-slate-900 hover:text-white"
            >
              Analytics
            </Link>
            <Link
              to="/integrations"
              className="block px-3 py-2 rounded-md text-slate-300 hover:bg-slate-900 hover:text-white"
            >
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

      {/* Main Content */}
      <main className="flex-1 p-6 md:p-10 max-w-5xl space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium bg-indigo-50 text-indigo-700 mb-2">
              Phase 2 — Authentication &amp; Workspaces
            </span>
            <h2 className="text-2xl font-semibold tracking-tight text-slate-900">
              {activeOrg?.name}
            </h2>
            <p className="text-sm text-slate-500">
              Your role:{" "}
              <span className="font-medium capitalize text-slate-700">{activeOrg?.role}</span>
            </p>
          </div>
          <div className="flex md:hidden items-center gap-2">
            <Link
              to="/workspaces"
              className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium"
            >
              Workspaces
            </Link>
            <button
              onClick={handleLogout}
              className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-rose-600"
            >
              Sign out
            </button>
          </div>
        </div>

        {/* System Health */}
        {health && (
          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <div className="flex items-center justify-between mb-3">
              <h3 className="text-sm font-semibold text-slate-900 flex items-center gap-2">
                <Activity className="h-4 w-4 text-indigo-600" />
                Platform Status
              </h3>
              <span className="inline-flex items-center gap-1 text-xs font-medium px-2.5 py-0.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200">
                <CheckCircle2 className="h-3.5 w-3.5" />
                {health.status.toUpperCase()}
              </span>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-sm">
              <div className="rounded-lg bg-slate-50 p-3 border border-slate-100">
                <p className="text-xs text-slate-500">Environment</p>
                <p className="font-semibold capitalize mt-0.5">{health.environment}</p>
              </div>
              <div className="rounded-lg bg-slate-50 p-3 border border-slate-100">
                <p className="text-xs text-slate-500 flex items-center gap-1">
                  <Database className="h-3.5 w-3.5" /> PostgreSQL
                </p>
                <p className="font-semibold capitalize mt-0.5">{health.database}</p>
              </div>
            </div>
          </div>
        )}

        {/* Team & Roles */}
        <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="flex items-center justify-between mb-4">
            <h3 className="text-base font-semibold text-slate-900 flex items-center gap-2">
              <Users className="h-4 w-4 text-indigo-600" />
              Workspace Members &amp; Roles
            </h3>
            <span className="text-xs text-slate-500 flex items-center gap-1">
              <Shield className="h-3.5 w-3.5" />
              Strict Tenant Isolation Active
            </span>
          </div>

          {memberError && (
            <div className="mb-4 rounded-lg bg-rose-50 border border-rose-200 p-3 text-sm text-rose-800">
              {memberError}
            </div>
          )}

          {canAddMembers && (
            <form onSubmit={handleAddMember} className="mb-5 flex flex-col sm:flex-row gap-2.5">
              <input
                type="email"
                required
                value={memberEmail}
                onChange={(e) => setMemberEmail(e.target.value)}
                placeholder="Existing user email to add..."
                className="flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
              />
              <select
                value={memberRole}
                onChange={(e) => setMemberRole(e.target.value as "owner" | "admin" | "agent")}
                className="rounded-lg border border-slate-300 px-3 py-2 text-sm bg-white"
              >
                <option value="agent">Agent</option>
                <option value="admin">Admin</option>
                {isOwner && <option value="owner">Owner</option>}
              </select>
              <button
                type="submit"
                disabled={addingMember}
                className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-slate-950 hover:bg-slate-800 text-white px-4 py-2 text-sm font-medium cursor-pointer"
              >
                <UserPlus className="h-4 w-4" />
                {addingMember ? "Adding..." : "Add member"}
              </button>
            </form>
          )}

          {membersLoading ? (
            <p className="text-sm text-slate-500">Loading workspace members...</p>
          ) : (
            <div className="divide-y divide-slate-100 border border-slate-100 rounded-lg">
              {members.map((m) => (
                <div
                  key={m.id}
                  className="flex items-center justify-between p-3.5 text-sm"
                >
                  <div>
                    <p className="font-medium text-slate-900">{m.full_name}</p>
                    <p className="text-xs text-slate-500">{m.email}</p>
                  </div>
                  {isOwner ? (
                    <select
                      value={m.role}
                      onChange={(e) =>
                        handleRoleChange(
                          m.id,
                          e.target.value as "owner" | "admin" | "agent"
                        )
                      }
                      className="rounded-md border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium capitalize"
                    >
                      <option value="owner">Owner</option>
                      <option value="admin">Admin</option>
                      <option value="agent">Agent</option>
                    </select>
                  ) : (
                    <span className="px-2.5 py-0.5 rounded-full text-xs font-medium capitalize bg-slate-100 text-slate-700">
                      {m.role}
                    </span>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      </main>
    </div>
  );
}
