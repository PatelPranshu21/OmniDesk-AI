import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { ArrowLeft, Info, Mail, MessageSquare } from "lucide-react";
import { apiForgotPassword } from "../lib/api";

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    try {
      const res = await apiForgotPassword(email);
      setNotice(res.message);
    } catch {
      setNotice(
        "Password reset email delivery is not configured in local development mode."
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-slate-50 px-4 py-12">
      <div className="w-full max-w-md">
        <div className="flex flex-col items-center mb-8">
          <div className="h-11 w-11 rounded-xl bg-slate-950 flex items-center justify-center shadow-sm mb-3">
            <MessageSquare className="h-6 w-6 text-indigo-400" />
          </div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
            Reset your password
          </h1>
          <p className="text-sm text-slate-500 mt-1">
            Enter your account email to request a reset link
          </p>
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-6 sm:p-8 shadow-sm">
          {notice && (
            <div className="mb-5 flex items-start gap-2.5 rounded-lg bg-amber-50 border border-amber-200 p-3.5 text-sm text-amber-900">
              <Info className="h-4 w-4 shrink-0 mt-0.5 text-amber-600" />
              <span>{notice}</span>
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label className="block text-sm font-medium text-slate-700 mb-1.5">
                Email address
              </label>
              <div className="relative">
                <Mail className="h-4 w-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="you@company.com"
                  className="w-full rounded-lg border border-slate-300 pl-9 pr-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500"
                />
              </div>
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="w-full rounded-lg bg-slate-950 hover:bg-slate-800 disabled:opacity-60 text-white font-medium py-2.5 text-sm transition-colors cursor-pointer"
            >
              {submitting ? "Checking..." : "Request password reset"}
            </button>
          </form>

          <div className="mt-6 text-center">
            <Link
              to="/login"
              className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-slate-900"
            >
              <ArrowLeft className="h-4 w-4" />
              Back to sign in
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
}
