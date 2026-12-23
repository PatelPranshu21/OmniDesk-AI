import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  BarChart3,
  Building2,
  Inbox,
  LogOut,
  Mail,
  MessageSquare,
  Phone,
  Plug,
  Search,
  Users,
} from "lucide-react";
import { ChannelBadge } from "../components/ChannelIcons";
import { useAuth } from "../contexts/AuthContext";
import {
  apiGetCustomerDetail,
  apiListCustomers,
  apiUpdateCustomer,
} from "../lib/crmAnalyticsApi";

export default function CustomersPage() {
  const { user, activeOrg, logout } = useAuth();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const orgId = activeOrg?.id || "";
  const [search, setSearch] = useState("");
  const [platform, setPlatform] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [editEmail, setEditEmail] = useState("");
  const [editPhone, setEditPhone] = useState("");
  const [saving, setSaving] = useState(false);

  const { data: listData, isLoading } = useQuery({
    queryKey: ["customers", orgId, search, platform],
    queryFn: () =>
      apiListCustomers(orgId, {
        search: search.trim() || undefined,
        platform: platform || undefined,
      }),
    enabled: Boolean(orgId),
  });

  const activeCustomerId = selectedId || listData?.items[0]?.id || null;

  const { data: detail } = useQuery({
    queryKey: ["customer-detail", orgId, activeCustomerId],
    queryFn: async () => {
      const res = await apiGetCustomerDetail(orgId, activeCustomerId!);
      setEditEmail(res.customer.email || "");
      setEditPhone(res.customer.phone || "");
      return res;
    },
    enabled: Boolean(orgId && activeCustomerId),
  });

  const handleSaveProfile = async (e: FormEvent) => {
    e.preventDefault();
    if (!orgId || !activeCustomerId) return;
    setSaving(true);
    try {
      await apiUpdateCustomer(orgId, activeCustomerId, {
        email: editEmail,
        phone: editPhone,
      });
      queryClient.invalidateQueries({ queryKey: ["customers", orgId] });
      queryClient.invalidateQueries({ queryKey: ["customer-detail", orgId, activeCustomerId] });
    } finally {
      setSaving(false);
    }
  };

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
              to="/customers"
              className="flex items-center gap-2 px-3 py-2 rounded-md bg-slate-900 text-white font-medium"
            >
              <Users className="h-4 w-4 text-indigo-400" />
              Customers CRM
            </Link>
            <Link
              to="/analytics"
              className="flex items-center gap-2 px-3 py-2 rounded-md text-slate-300 hover:bg-slate-900 hover:text-white"
            >
              <BarChart3 className="h-4 w-4" />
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
        <div>
          <h2 className="text-2xl font-semibold tracking-tight text-slate-900">Customers CRM</h2>
          <p className="text-sm text-slate-500 mt-1">
            Platform identities are kept separate by default and never auto-merged by display name.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <div className="relative flex-1 min-w-[220px]">
            <Search className="h-4 w-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search customers by name, email, or phone..."
              className="w-full rounded-lg border border-slate-300 bg-white pl-9 pr-3 py-2 text-sm"
            />
          </div>
          <select
            value={platform}
            onChange={(e) => setPlatform(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
          >
            <option value="">All platforms</option>
            <option value="whatsapp">WhatsApp</option>
            <option value="instagram">Instagram</option>
          </select>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          {/* Directory Table */}
          <div className="lg:col-span-2 rounded-xl border border-slate-200 bg-white shadow-sm overflow-hidden">
            {isLoading ? (
              <p className="p-6 text-sm text-slate-500">Loading customers...</p>
            ) : !listData || listData.items.length === 0 ? (
              <p className="p-6 text-sm text-slate-500">
                No customers found. Load demo conversations in the Unified Inbox to populate.
              </p>
            ) : (
              <div className="divide-y divide-slate-100">
                {listData.items.map((c) => (
                  <button
                    key={c.id}
                    onClick={() => setSelectedId(c.id)}
                    className={`w-full text-left p-4 hover:bg-slate-50 flex items-center justify-between gap-4 cursor-pointer ${
                      c.id === activeCustomerId ? "bg-indigo-50/50" : ""
                    }`}
                  >
                    <div>
                      <p className="font-medium text-sm text-slate-900">{c.display_name}</p>
                      <p className="text-xs text-slate-500 mt-0.5">
                        {c.email || c.phone || "No direct contact info"}
                      </p>
                      <div className="flex flex-wrap gap-1.5 mt-2">
                        {c.identities.map((i) => (
                          <ChannelBadge key={i.id} platform={i.platform} />
                        ))}
                        {c.tags.map((t) => (
                          <span
                            key={t.id}
                            className="rounded-full bg-indigo-50 text-indigo-700 px-2 py-0.5 text-[11px]"
                          >
                            {t.name}
                          </span>
                        ))}
                      </div>
                    </div>
                    <div className="text-right text-xs text-slate-500 shrink-0">
                      <p className="font-medium text-slate-700">
                        {c.conversation_count} conv{c.conversation_count === 1 ? "" : "s"}
                      </p>
                      {c.last_interaction_at && (
                        <p className="mt-0.5">
                          {new Date(c.last_interaction_at).toLocaleDateString()}
                        </p>
                      )}
                    </div>
                  </button>
                ))}
              </div>
            )}
          </div>

          {/* Detail Panel */}
          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm space-y-5 h-fit">
            {detail ? (
              <>
                <div>
                  <h3 className="font-semibold text-base text-slate-900">
                    {detail.customer.display_name}
                  </h3>
                  <p className="text-xs text-slate-500 mt-0.5">
                    Created {new Date(detail.customer.created_at).toLocaleDateString()}
                  </p>
                </div>

                <form onSubmit={handleSaveProfile} className="space-y-3 text-xs">
                  <div>
                    <label className="block text-slate-600 mb-1 flex items-center gap-1">
                      <Mail className="h-3.5 w-3.5" /> Email
                    </label>
                    <input
                      type="email"
                      value={editEmail}
                      onChange={(e) => setEditEmail(e.target.value)}
                      className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
                    />
                  </div>
                  <div>
                    <label className="block text-slate-600 mb-1 flex items-center gap-1">
                      <Phone className="h-3.5 w-3.5" /> Phone
                    </label>
                    <input
                      type="text"
                      value={editPhone}
                      onChange={(e) => setEditPhone(e.target.value)}
                      className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
                    />
                  </div>
                  <button
                    type="submit"
                    disabled={saving}
                    className="w-full rounded-lg bg-slate-950 hover:bg-slate-800 text-white py-1.5 text-xs font-medium cursor-pointer"
                  >
                    {saving ? "Saving..." : "Update Contact Details"}
                  </button>
                </form>

                <div className="pt-4 border-t border-slate-100">
                  <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-2">
                    Conversation History ({detail.conversations.length})
                  </h4>
                  <div className="space-y-2">
                    {detail.conversations.map((conv) => (
                      <Link
                        key={conv.id}
                        to="/inbox"
                        className="block rounded-lg border border-slate-100 bg-slate-50 p-2.5 hover:border-indigo-200 text-xs"
                      >
                        <div className="flex items-center justify-between">
                          <ChannelBadge platform={conv.platform} />
                          <span className="capitalize text-slate-500">{conv.status}</span>
                        </div>
                        <p className="text-slate-600 line-clamp-1 mt-1">
                          {conv.last_message_preview || "No preview"}
                        </p>
                      </Link>
                    ))}
                  </div>
                </div>
              </>
            ) : (
              <p className="text-xs text-slate-500">Select a customer to view details.</p>
            )}
          </div>
        </div>
      </main>
    </div>
  );
}
