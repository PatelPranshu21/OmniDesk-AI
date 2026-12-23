import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { AlertCircle, ArrowRight, Building2, LogOut, Plus } from "lucide-react";
import axios from "axios";
import { useAuth } from "../contexts/AuthContext";
import { apiCreateOrganization } from "../lib/api";

export default function WorkspacesPage() {
  const { user, organizations, selectOrg, refreshMe, logout } = useAuth();
  const navigate = useNavigate();
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);

  const handleSelect = (orgId: string) => {
    selectOrg(orgId);
    navigate("/dashboard");
  };

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;
    setError(null);
    setCreating(true);
    try {
      const created = await apiCreateOrganization({ name: name.trim() });
      await refreshMe();
      selectOrg(created.id);
      navigate("/dashboard");
    } catch (err) {
      if (axios.isAxiosError(err)) {
        setError(err.response?.data?.detail || "Could not create workspace");
      } else {
        setError("Could not create workspace");
      }
    } finally {
      setCreating(false);
    }
  };

  const handleLogout = async () => {
    await logout();
    navigate("/login", { replace: true });
  };

  return (
    <div className="min-h-screen bg-slate-50 px-4 py-12">
      <div className="max-w-2xl mx-auto">
        <div className="flex items-center justify-between mb-8">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
              Select a workspace
            </h1>
            <p className="text-sm text-slate-500 mt-1">
              Signed in as <span className="font-medium text-slate-700">{user?.email}</span>
            </p>
          </div>
          <button
            onClick={handleLogout}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-100 cursor-pointer"
          >
            <LogOut className="h-4 w-4" />
            Sign out
          </button>
        </div>

        {organizations.length > 0 && (
          <div className="mb-8 space-y-3">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
              Your workspaces
            </h2>
            {organizations.map((org) => (
              <button
                key={org.id}
                onClick={() => handleSelect(org.id)}
                className="w-full flex items-center justify-between rounded-xl border border-slate-200 bg-white p-4 hover:border-indigo-300 hover:shadow-sm transition-all text-left cursor-pointer"
              >
                <div className="flex items-center gap-3.5">
                  <div className="h-10 w-10 rounded-lg bg-slate-900 text-white flex items-center justify-center font-semibold">
                    {org.name.charAt(0).toUpperCase()}
                  </div>
                  <div>
                    <p className="font-medium text-slate-900">{org.name}</p>
                    <p className="text-xs text-slate-500">/{org.slug}</p>
                  </div>
                </div>
                <div className="flex items-center gap-3">
                  <span className="px-2.5 py-0.5 rounded-full text-xs font-medium capitalize bg-indigo-50 text-indigo-700 border border-indigo-100">
                    {org.role}
                  </span>
                  <ArrowRight className="h-4 w-4 text-slate-400" />
                </div>
              </button>
            ))}
          </div>
        )}

        <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="flex items-center gap-2 mb-4">
            <Building2 className="h-5 w-5 text-indigo-600" />
            <h2 className="font-semibold text-slate-900">Create a new workspace</h2>
          </div>

          {error && (
            <div className="mb-4 flex items-start gap-2 rounded-lg bg-rose-50 border border-rose-200 p-3 text-sm text-rose-800">
              <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
              <span>{error}</span>
            </div>
          )}

          <form onSubmit={handleCreate} className="flex flex-col sm:flex-row gap-3">
            <input
              type="text"
              required
              minLength={2}
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. Acme Support Team"
              className="flex-1 rounded-lg border border-slate-300 px-3.5 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500"
            />
            <button
              type="submit"
              disabled={creating}
              className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-slate-950 hover:bg-slate-800 disabled:opacity-60 text-white font-medium px-4 py-2 text-sm cursor-pointer"
            >
              <Plus className="h-4 w-4" />
              {creating ? "Creating..." : "Create workspace"}
            </button>
          </form>
        </div>
      </div>
    </div>
  );
}
