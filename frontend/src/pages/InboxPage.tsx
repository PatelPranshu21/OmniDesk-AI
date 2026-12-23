import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowDown,
  Building2,
  Check,
  CheckCheck,
  FileText,
  Inbox,
  LogOut,
  Mail,
  MessageSquare,
  Phone,
  Search,
  SmilePlus,
  Sparkles,
  StickyNote,
  Tag,
  X,
} from "lucide-react";
import { ChannelBadge } from "../components/ChannelIcons";
import MessageComposer from "../components/MessageComposer";
import { useAuth } from "../contexts/AuthContext";
import { useInboxWebSocket } from "../hooks/useInboxWebSocket";
import { apiUploadAttachment, getAttachmentDownloadUrl } from "../lib/composerApi";
import {
  apiAddNote,
  apiAddTag,
  apiGetConversationDetail,
  apiListConversations,
  apiReactToMessage,
  apiRemoveTag,
  apiSeedDemoInbox,
  apiSendMessage,
  apiUpdateConversationRead,
  apiUpdateConversationStatus,
  type ConversationDetailOut,
  type ConversationStatus,
  type MessageOut,
  type PaginatedConversationsOut,
} from "../lib/inboxApi";

const MESSAGE_GROUP_THRESHOLD_MS = 5 * 60 * 1000;

export function shouldGroupMessages(
  prev: MessageOut,
  next: MessageOut,
  thresholdMs = MESSAGE_GROUP_THRESHOLD_MS
): boolean {
  if (prev.direction !== next.direction) return false;
  if (prev.direction === "outbound" && prev.sender_user_id !== next.sender_user_id) {
    return false;
  }
  const prevMs = new Date(prev.sent_at).getTime();
  const nextMs = new Date(next.sent_at).getTime();
  if (Number.isNaN(prevMs) || Number.isNaN(nextMs)) return false;
  return Math.abs(nextMs - prevMs) <= thresholdMs;
}

// Meta's Instagram Send API (Graph API v27.0) officially supports "love" (❤️) for outbound reactions.
const OWNER_REACTION_OPTIONS = [
  { reaction: "love", emoji: "❤️" },
] as const;

function formatShortTime(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function StatusPill({ status }: { status: string }) {
  const styles: Record<string, string> = {
    open: "bg-blue-50 text-blue-700 border-blue-200",
    pending: "bg-amber-50 text-amber-700 border-amber-200",
    resolved: "bg-slate-100 text-slate-600 border-slate-200",
  };
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-medium capitalize ${
        styles[status] || styles.open
      }`}
    >
      {status}
    </span>
  );
}

function CustomerAvatar({
  name,
  avatarUrl,
  size = "md",
}: {
  name: string;
  avatarUrl?: string | null;
  size?: "sm" | "md" | "lg";
}) {
  const [imgFailed, setImgFailed] = useState(false);
  const dims =
    size === "lg" ? "h-11 w-11 text-sm" : size === "sm" ? "h-7 w-7 text-[11px]" : "h-9 w-9 text-xs";
  const initials = (name || "?")
    .replace(/^@/, "")
    .split(/\s+/)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase() || "")
    .join("");

  if (avatarUrl && !imgFailed) {
    return (
      <img
        src={avatarUrl}
        alt={name}
        onError={() => setImgFailed(true)}
        className={`${dims} rounded-full object-cover shrink-0 border border-slate-200`}
      />
    );
  }
  return (
    <div
      className={`${dims} rounded-full bg-slate-200 text-slate-700 font-semibold flex items-center justify-center shrink-0`}
    >
      {initials || "?"}
    </div>
  );
}

export default function InboxPage() {
  const { user, activeOrg, logout } = useAuth();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [selectedConvId, setSelectedConvId] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [platformFilter, setPlatformFilter] = useState<string>("");
  const [statusFilter, setStatusFilter] = useState<string>("");

  const [sending, setSending] = useState(false);
  const [noteText, setNoteText] = useState("");
  const [tagInput, setTagInput] = useState("");
  const [openReactionMsgId, setOpenReactionMsgId] = useState<string | null>(null);
  const [reactionError, setReactionError] = useState<string | null>(null);
  const [showNewMessagesBanner, setShowNewMessagesBanner] = useState(false);

  const messagesContainerRef = useRef<HTMLDivElement | null>(null);
  const messagesContentRef = useRef<HTMLDivElement | null>(null);
  const messagesEndRef = useRef<HTMLDivElement | null>(null);
  const isNearBottomRef = useRef(true);
  const lastConvIdRef = useRef<string | null>(null);
  const lastMsgCountRef = useRef(0);

  const orgId = activeOrg?.id || "";

  const { data: convList, isLoading: listLoading } = useQuery({
    queryKey: ["conversations", orgId, platformFilter, statusFilter, search],
    queryFn: () =>
      apiListConversations(orgId, {
        platform: platformFilter || undefined,
        status: statusFilter || undefined,
        search: search.trim() || undefined,
      }),
    enabled: Boolean(orgId),
  });

  const activeConvId = selectedConvId || convList?.items[0]?.id || null;
  const wsState = useInboxWebSocket(orgId || undefined, activeConvId);
  const markingReadRef = useRef<Set<string>>(new Set());

  const activeConvSummary = convList?.items.find((c) => c.id === activeConvId) ?? null;

  useEffect(() => {
    if (!orgId || !activeConvId || !activeConvSummary || activeConvSummary.unread_count <= 0) {
      return;
    }
    const key = `${activeConvId}:${activeConvSummary.unread_count}`;
    if (markingReadRef.current.has(key)) {
      return;
    }
    markingReadRef.current.add(key);

    // Optimistically clear unread_count for only the active conversation
    queryClient.setQueriesData<PaginatedConversationsOut>(
      { queryKey: ["conversations", orgId] },
      (old) => {
        if (!old) return old;
        return {
          ...old,
          items: old.items.map((item) =>
            item.id === activeConvId ? { ...item, unread_count: 0 } : item
          ),
        };
      }
    );

    apiUpdateConversationRead(orgId, activeConvId, false)
      .then(() => {
        queryClient.invalidateQueries({ queryKey: ["conversations", orgId] });
        queryClient.invalidateQueries({ queryKey: ["analytics", orgId] });
        queryClient.invalidateQueries({
          queryKey: ["conversation-detail", orgId, activeConvId],
        });
      })
      .finally(() => {
        markingReadRef.current.delete(key);
      });
  }, [orgId, activeConvId, activeConvSummary?.unread_count, queryClient]);

  const { data: detail, isLoading: detailLoading } = useQuery({
    queryKey: ["conversation-detail", orgId, activeConvId],
    queryFn: () => apiGetConversationDetail(orgId, activeConvId!),
    enabled: Boolean(orgId && activeConvId),
  });

  const scrollToBottom = (behavior: ScrollBehavior = "auto") => {
    const container = messagesContainerRef.current;
    if (container && behavior === "auto") {
      container.scrollTop = container.scrollHeight;
    } else if (messagesEndRef.current && typeof messagesEndRef.current.scrollIntoView === "function") {
      messagesEndRef.current.scrollIntoView({ behavior });
    } else if (container) {
      container.scrollTop = container.scrollHeight;
    }
    isNearBottomRef.current = true;
    setShowNewMessagesBanner(false);
  };

  const handleMessagesScroll = () => {
    const el = messagesContainerRef.current;
    if (!el) return;
    const distanceFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight;
    const nearBottom = distanceFromBottom <= 80;
    isNearBottomRef.current = nearBottom;
    if (nearBottom) {
      setShowNewMessagesBanner(false);
    }
  };

  // Auto-scroll on conversation open/switch, sending, and incoming messages
  useEffect(() => {
    if (!activeConvId || !detail?.messages) return;
    const msgCount = detail.messages.length;

    if (lastConvIdRef.current !== activeConvId) {
      lastConvIdRef.current = activeConvId;
      lastMsgCountRef.current = msgCount;
      setOpenReactionMsgId(null);
      setReactionError(null);
      scrollToBottom("auto");
      requestAnimationFrame(() => scrollToBottom("auto"));
      return;
    }

    if (msgCount > lastMsgCountRef.current) {
      const latestMsg = detail.messages[msgCount - 1];
      if (latestMsg?.direction === "outbound" || isNearBottomRef.current) {
        scrollToBottom("smooth");
      } else {
        setShowNewMessagesBanner(true);
      }
    }
    lastMsgCountRef.current = msgCount;
  }, [activeConvId, detail?.messages]);

  // Keep pinned to bottom if attachments/images change content height while near bottom
  useEffect(() => {
    const contentEl = messagesContentRef.current;
    if (!contentEl || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(() => {
      if (isNearBottomRef.current && messagesContainerRef.current) {
        messagesContainerRef.current.scrollTop = messagesContainerRef.current.scrollHeight;
      }
    });
    observer.observe(contentEl);
    return () => observer.disconnect();
  }, [activeConvId, detailLoading]);

  const handleOwnerReaction = async (
    messageId: string,
    reaction: string,
    emoji: string,
    forceUnreact = false
  ) => {
    if (!orgId || !activeConvId || !detail) return;
    setOpenReactionMsgId(null);
    setReactionError(null);

    const customerIds = new Set(detail.customer.identities.map((i) => i.platform_user_id));
    const targetMsg = detail.messages.find((m) => m.id === messageId);
    const existingOwnerRx = targetMsg?.reactions?.find(
      (r) => !customerIds.has(r.reactor_platform_id)
    );
    const shouldUnreact =
      forceUnreact || (existingOwnerRx && existingOwnerRx.emoji === emoji);
    const action: "react" | "unreact" = shouldUnreact ? "unreact" : "react";

    const queryKey = ["conversation-detail", orgId, activeConvId];
    const previousDetail = queryClient.getQueryData<ConversationDetailOut>(queryKey);

    // Optimistic update
    queryClient.setQueryData<ConversationDetailOut>(queryKey, (old) => {
      if (!old) return old;
      return {
        ...old,
        messages: old.messages.map((m) => {
          if (m.id !== messageId) return m;
          const others = (m.reactions || []).filter((r) => customerIds.has(r.reactor_platform_id));
          if (action === "unreact") {
            return { ...m, reactions: others };
          }
          return {
            ...m,
            reactions: [
              ...others,
              {
                id: existingOwnerRx?.id || `optimistic-${messageId}`,
                reactor_platform_id: existingOwnerRx?.reactor_platform_id || "owner",
                reaction,
                emoji,
              },
            ],
          };
        }),
      };
    });

    try {
      const updatedReactions = await apiReactToMessage(orgId, messageId, {
        action,
        reaction: action === "react" ? reaction : undefined,
        emoji: action === "react" ? emoji : undefined,
      });
      queryClient.setQueryData<ConversationDetailOut>(queryKey, (old) => {
        if (!old) return old;
        return {
          ...old,
          messages: old.messages.map((m) =>
            m.id === messageId ? { ...m, reactions: updatedReactions } : m
          ),
        };
      });
    } catch (err: unknown) {
      // Rollback optimistic update on failure
      if (previousDetail) {
        queryClient.setQueryData(queryKey, previousDetail);
      }
      const msg =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Failed to update reaction.";
      setReactionError(msg);
    }
  };

  const invalidateInbox = () => {
    queryClient.invalidateQueries({ queryKey: ["conversations", orgId] });
    queryClient.invalidateQueries({ queryKey: ["analytics", orgId] });
    if (activeConvId) {
      queryClient.invalidateQueries({ queryKey: ["conversation-detail", orgId, activeConvId] });
    }
  };

  const handleSendReply = async (content: string, attachment: File | null) => {
    if (!activeConvId || !orgId || sending) return;
    setSending(true);
    try {
      const sent = await apiSendMessage(orgId, activeConvId, content);
      if (attachment) {
        await apiUploadAttachment(orgId, sent.id, attachment);
      }
      invalidateInbox();
    } finally {
      setSending(false);
    }
  };

  const handleStatusChange = async (newStatus: ConversationStatus) => {
    if (!activeConvId || !orgId) return;
    await apiUpdateConversationStatus(orgId, activeConvId, newStatus);
    invalidateInbox();
  };

  const handleAddNote = async (e: FormEvent) => {
    e.preventDefault();
    if (!noteText.trim() || !activeConvId || !orgId) return;
    await apiAddNote(orgId, activeConvId, noteText.trim());
    setNoteText("");
    invalidateInbox();
  };

  const handleAddTag = async (e: FormEvent) => {
    e.preventDefault();
    if (!tagInput.trim() || !activeConvId || !orgId) return;
    await apiAddTag(orgId, activeConvId, tagInput.trim());
    setTagInput("");
    invalidateInbox();
  };

  const handleRemoveTag = async (tagId: string) => {
    if (!activeConvId || !orgId) return;
    await apiRemoveTag(orgId, activeConvId, tagId);
    invalidateInbox();
  };

  const handleSeedDemo = async () => {
    if (!orgId) return;
    await apiSeedDemoInbox(orgId);
    invalidateInbox();
  };

  const handleLogout = async () => {
    await logout();
    navigate("/login", { replace: true });
  };

  return (
    <div className="h-screen flex bg-slate-50 text-slate-900 overflow-hidden">
      {/* Dark Navigation Sidebar */}
      <aside className="hidden lg:flex w-56 shrink-0 flex-col justify-between bg-slate-950 text-slate-100 border-r border-slate-800 p-4">
        <div>
          <div className="flex items-center gap-2.5 pb-4 border-b border-slate-800">
            <div className="h-8 w-8 rounded-lg bg-indigo-600 flex items-center justify-center">
              <MessageSquare className="h-4 w-4 text-white" />
            </div>
            <div className="min-w-0">
              <h1 className="font-semibold text-sm tracking-tight">OmniDesk</h1>
              <p className="text-[11px] text-slate-400 truncate">{activeOrg?.name}</p>
            </div>
          </div>

          <nav className="mt-4 space-y-1 text-sm">
            <Link
              to="/dashboard"
              className="flex items-center gap-2 px-3 py-2 rounded-md text-slate-400 hover:bg-slate-900 hover:text-white"
            >
              Overview &amp; Team
            </Link>
            <Link
              to="/inbox"
              className="flex items-center gap-2 px-3 py-2 rounded-md bg-slate-900 text-white font-medium"
            >
              <Inbox className="h-4 w-4 text-indigo-400" />
              Unified Inbox
            </Link>
            <Link
              to="/customers"
              className="flex items-center gap-2 px-3 py-2 rounded-md text-slate-400 hover:bg-slate-900 hover:text-white"
            >
              Customers CRM
            </Link>
            <Link
              to="/analytics"
              className="flex items-center gap-2 px-3 py-2 rounded-md text-slate-400 hover:bg-slate-900 hover:text-white"
            >
              Analytics
            </Link>
            <Link
              to="/integrations"
              className="flex items-center gap-2 px-3 py-2 rounded-md text-slate-400 hover:bg-slate-900 hover:text-white"
            >
              Integrations
            </Link>
          </nav>
        </div>

        <div className="pt-3 border-t border-slate-800 space-y-1.5">
          <Link
            to="/workspaces"
            className="flex items-center gap-2 px-3 py-1.5 rounded-md text-xs text-slate-300 hover:bg-slate-900"
          >
            <Building2 className="h-3.5 w-3.5" />
            Switch workspace
          </Link>
          <div className="px-3 py-1">
            <p className="text-xs font-medium text-white truncate">{user?.full_name}</p>
            <p className="text-[11px] text-slate-400 truncate">{user?.email}</p>
          </div>
          <button
            onClick={handleLogout}
            className="w-full flex items-center gap-2 px-3 py-1.5 rounded-md text-xs text-rose-300 hover:bg-slate-900 cursor-pointer"
          >
            <LogOut className="h-3.5 w-3.5" />
            Sign out
          </button>
        </div>
      </aside>

      {/* Main 3-Column Inbox Area */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Top Header Bar */}
        <header className="h-12 shrink-0 bg-white border-b border-slate-200 px-4 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5 min-w-0">
            <span className="font-semibold text-sm text-slate-900">Unified Inbox</span>
            <span
              className={`inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[11px] font-medium ${
                wsState === "connected"
                  ? "bg-emerald-50 border-emerald-200 text-emerald-700"
                  : "bg-slate-100 border-slate-200 text-slate-600"
              }`}
            >
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  wsState === "connected" ? "bg-emerald-500" : "bg-amber-400"
                }`}
              />
              {wsState === "connected" ? "Live" : "Reconnecting"}
            </span>
          </div>
        </header>

        <div className="flex-1 flex min-h-0 overflow-hidden">
          {/* LEFT COLUMN — Conversation List */}
          <section className="w-80 xl:w-88 shrink-0 bg-white border-r border-slate-200 flex flex-col min-h-0">
            <div className="p-3 border-b border-slate-200 space-y-2.5">
              <div className="relative">
                <Search className="h-4 w-4 text-slate-400 absolute left-2.5 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search customers or messages..."
                  className="w-full rounded-lg border border-slate-200 bg-slate-50 pl-8 pr-3 py-1.5 text-xs focus:outline-none focus:ring-2 focus:ring-indigo-500 focus:bg-white"
                />
              </div>

              <div className="flex items-center gap-1.5">
                <select
                  aria-label="Filter by channel"
                  value={platformFilter}
                  onChange={(e) => setPlatformFilter(e.target.value)}
                  className="flex-1 rounded-md border border-slate-200 bg-white px-2 py-1 text-xs"
                >
                  <option value="">All channels</option>
                  <option value="whatsapp">WhatsApp</option>
                  <option value="instagram">Instagram</option>
                </select>
                <select
                  aria-label="Filter by status"
                  value={statusFilter}
                  onChange={(e) => setStatusFilter(e.target.value)}
                  className="flex-1 rounded-md border border-slate-200 bg-white px-2 py-1 text-xs"
                >
                  <option value="">All statuses</option>
                  <option value="open">Open</option>
                  <option value="pending">Pending</option>
                  <option value="resolved">Resolved</option>
                </select>
              </div>
            </div>

            <div className="flex-1 overflow-y-auto divide-y divide-slate-100">
              {listLoading ? (
                <div className="p-6 text-center text-xs text-slate-500">
                  Loading conversations...
                </div>
              ) : !convList || convList.items.length === 0 ? (
                <div className="p-6 text-center space-y-3">
                  <p className="text-xs text-slate-500">No conversations found.</p>
                  <button
                    onClick={handleSeedDemo}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-200 bg-indigo-50 hover:bg-indigo-100 text-indigo-700 px-3 py-1.5 text-xs font-medium cursor-pointer"
                  >
                    <Sparkles className="h-3.5 w-3.5" />
                    Load Demo Conversations
                  </button>
                </div>
              ) : (
                convList.items.map((conv) => {
                  const isSelected = conv.id === activeConvId;
                  return (
                    <button
                      key={conv.id}
                      onClick={() => setSelectedConvId(conv.id)}
                      className={`w-full text-left p-3.5 hover:bg-slate-50 transition-colors cursor-pointer ${
                        isSelected ? "bg-indigo-50/60 border-l-2 border-l-indigo-600" : ""
                      }`}
                    >
                      <div className="flex items-start gap-2.5 mb-1.5">
                        <CustomerAvatar
                          name={conv.customer_name}
                          avatarUrl={conv.customer_avatar_url}
                          size="sm"
                        />
                        <div className="flex-1 min-w-0">
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-medium text-sm text-slate-900 truncate">
                              {conv.customer_name}
                            </span>
                            <span className="text-[11px] text-slate-400 shrink-0">
                              {formatShortTime(conv.last_message_at)}
                            </span>
                          </div>
                          {conv.customer_handle &&
                            conv.customer_handle !== conv.customer_name && (
                              <p className="text-[11px] text-slate-500 truncate">
                                {conv.customer_handle}
                              </p>
                            )}
                        </div>
                      </div>
                      <p className="text-xs text-slate-600 line-clamp-1 mb-2">
                        {conv.last_message_preview || "No messages yet"}
                      </p>
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-1.5">
                          <ChannelBadge platform={conv.platform} />
                          <StatusPill status={conv.status} />
                        </div>
                        {conv.unread_count > 0 && (
                          <span className="inline-flex items-center justify-center min-w-[20px] h-5 px-1.5 rounded-full bg-indigo-600 text-white text-[11px] font-semibold">
                            {conv.unread_count}
                          </span>
                        )}
                      </div>
                    </button>
                  );
                })
              )}
            </div>
          </section>

          {/* MIDDLE COLUMN — Conversation History & Composer */}
          <section className="flex-1 flex flex-col min-w-0 bg-slate-50">
            {!activeConvId ? (
              <div className="flex-1 flex items-center justify-center text-sm text-slate-500">
                Select a conversation or load demo data to begin.
              </div>
            ) : detailLoading || !detail ? (
              <div className="flex-1 flex items-center justify-center text-sm text-slate-500">
                Loading messages...
              </div>
            ) : (
              <>
                {/* Conversation Header */}
                <div className="h-14 shrink-0 bg-white border-b border-slate-200 px-4 flex items-center justify-between gap-3">
                  <div className="flex items-center gap-2.5 min-w-0">
                    <CustomerAvatar
                      name={detail.customer.display_name}
                      avatarUrl={detail.customer.avatar_url}
                      size="sm"
                    />
                    <div className="min-w-0">
                      <h2 className="font-semibold text-sm text-slate-900 truncate">
                        {detail.customer.display_name}
                      </h2>
                      {detail.conversation.customer_handle &&
                        detail.conversation.customer_handle !== detail.customer.display_name && (
                          <p className="text-[11px] text-slate-500 truncate">
                            {detail.conversation.customer_handle}
                          </p>
                        )}
                    </div>
                    <ChannelBadge platform={detail.conversation.platform} />
                  </div>
                  <div className="flex items-center">
                    <select
                      aria-label="Conversation status"
                      value={detail.conversation.status}
                      onChange={(e) =>
                        handleStatusChange(e.target.value as ConversationStatus)
                      }
                      className="rounded-md border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium capitalize"
                    >
                      <option value="open">Open</option>
                      <option value="pending">Pending</option>
                      <option value="resolved">Resolved</option>
                    </select>
                  </div>
                </div>

                {/* Message History */}
                <div className="relative flex-1 flex flex-col min-h-0">
                  {reactionError && (
                    <div
                      role="alert"
                      className="mx-6 mt-3 flex items-center justify-between gap-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700"
                    >
                      <span>{reactionError}</span>
                      <button
                        type="button"
                        onClick={() => setReactionError(null)}
                        className="text-rose-500 hover:text-rose-700 cursor-pointer"
                        aria-label="Dismiss reaction error"
                      >
                        <X className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  )}
                  <div
                    ref={messagesContainerRef}
                    onScroll={handleMessagesScroll}
                    data-testid="messages-scroll-container"
                    className="flex-1 overflow-y-auto overflow-x-visible bg-[#F1F5F9] px-6 py-6"
                  >
                    <div ref={messagesContentRef}>
                      {detail.messages.map((msg, idx) => {
                        const isOutbound = msg.direction === "outbound";
                        const isInstagram = detail.conversation.platform === "instagram";
                        const customerIds = new Set(
                          detail.customer.identities.map((i) => i.platform_user_id)
                        );
                        const prevMsg = idx > 0 ? detail.messages[idx - 1] : null;
                        const nextMsg =
                          idx < detail.messages.length - 1 ? detail.messages[idx + 1] : null;
                        const groupedWithPrev = prevMsg ? shouldGroupMessages(prevMsg, msg) : false;
                        const isLastInGroup = !(nextMsg && shouldGroupMessages(msg, nextMsg));
                        const spacingClass =
                          idx === 0 ? "mt-0" : groupedWithPrev ? "mt-1.5" : "mt-5";
                        return (
                          <div
                            key={msg.id}
                            className={`group flex flex-col overflow-visible ${spacingClass} ${
                              isOutbound ? "items-end" : "items-start"
                            }`}
                          >
                            <div
                              className={`relative flex items-center gap-1.5 max-w-[82%] ${
                                isOutbound ? "flex-row-reverse" : "flex-row"
                              }`}
                            >
                              <div
                                className={`w-fit max-w-full rounded-2xl px-4 py-2.5 text-sm leading-relaxed ${
                                  msg.is_deleted
                                    ? "bg-slate-100 text-slate-500 border border-slate-200 italic rounded-bl-sm"
                                    : isOutbound
                                    ? "bg-slate-900 text-white rounded-br-sm chat-bubble-outgoing"
                                    : "bg-white text-slate-900 border border-slate-200/70 rounded-bl-sm chat-bubble-incoming"
                                }`}
                              >
                                {msg.message_type === "story_mention" && !msg.is_deleted && (
                                  <div className="mb-1.5 inline-flex items-center gap-1.5 rounded-full bg-fuchsia-50 text-fuchsia-700 border border-fuchsia-200 px-2 py-0.5 text-[11px] font-medium">
                                    <span>Story Mention</span>
                                    {msg.story_mention_url && (
                                      <a
                                        href={msg.story_mention_url}
                                        target="_blank"
                                        rel="noreferrer"
                                        className="underline hover:text-fuchsia-900"
                                      >
                                        View Story
                                      </a>
                                    )}
                                  </div>
                                )}
                                <p className="whitespace-pre-wrap break-words">
                                  {msg.is_deleted ? "This message was unsent." : msg.content}
                                </p>
                                {!msg.is_deleted && msg.attachments && msg.attachments.length > 0 && (
                                  <div className="mt-2 space-y-1.5">
                                    {msg.attachments.map((att) => (
                                      <a
                                        key={att.id}
                                        href={getAttachmentDownloadUrl(orgId, att.id)}
                                        target="_blank"
                                        rel="noreferrer"
                                        className={`flex items-center gap-2 rounded-lg px-2.5 py-1.5 text-xs border ${
                                          isOutbound
                                            ? "bg-slate-800 border-slate-700 text-slate-100 hover:bg-slate-700"
                                            : "bg-slate-50 border-slate-200 text-slate-800 hover:bg-slate-100"
                                        }`}
                                      >
                                        <FileText className="h-3.5 w-3.5 shrink-0" />
                                        <span className="truncate max-w-[200px]">{att.file_name}</span>
                                      </a>
                                    ))}
                                  </div>
                                )}
                              </div>

                              {/* Instagram owner hover reaction trigger */}
                              {isInstagram && !msg.is_deleted && (
                                <div className="relative">
                                  <button
                                    type="button"
                                    aria-label="React to message"
                                    onClick={() =>
                                      setOpenReactionMsgId((prev) =>
                                        prev === msg.id ? null : msg.id
                                      )
                                    }
                                    className="opacity-0 group-hover:opacity-100 focus:opacity-100 transition-opacity p-1.5 rounded-full bg-white/90 hover:bg-white border border-slate-200 text-slate-500 hover:text-slate-800 shadow-xs cursor-pointer"
                                  >
                                    <SmilePlus className="h-3.5 w-3.5" />
                                  </button>
                                  {openReactionMsgId === msg.id && (
                                    <div
                                      role="menu"
                                      aria-label="Reaction picker"
                                      className={`absolute bottom-full mb-1.5 z-20 flex items-center gap-1 rounded-full bg-white border border-slate-200 shadow-lg px-2 py-1 ${
                                        isOutbound ? "right-0" : "left-0"
                                      }`}
                                    >
                                      {OWNER_REACTION_OPTIONS.map((opt) => (
                                        <button
                                          key={opt.reaction}
                                          type="button"
                                          title={opt.reaction}
                                          aria-label={`React ${opt.reaction}`}
                                          onClick={() =>
                                            handleOwnerReaction(msg.id, opt.reaction, opt.emoji)
                                          }
                                          className="h-7 w-7 flex items-center justify-center rounded-full hover:bg-slate-100 text-base transition-transform hover:scale-110 cursor-pointer"
                                        >
                                          {opt.emoji}
                                        </button>
                                      ))}
                                    </div>
                                  )}
                                </div>
                              )}
                            </div>

                            {!msg.is_deleted && msg.reactions && msg.reactions.length > 0 && (
                              <div className="mt-1 flex flex-wrap items-center gap-1 px-1">
                                {msg.reactions.map((rx) => {
                                  const isOwnerRx = !customerIds.has(rx.reactor_platform_id);
                                  return isOwnerRx && isInstagram ? (
                                    <button
                                      key={rx.id}
                                      type="button"
                                      title="Your reaction (click to remove)"
                                      onClick={() =>
                                        handleOwnerReaction(msg.id, rx.reaction, rx.emoji, true)
                                      }
                                      className="inline-flex items-center rounded-full bg-indigo-50 border border-indigo-300 shadow-xs px-1.5 py-0.5 text-xs cursor-pointer hover:bg-indigo-100"
                                    >
                                      {rx.emoji}
                                    </button>
                                  ) : (
                                    <span
                                      key={rx.id}
                                      title={`Customer reaction: ${rx.reaction}`}
                                      className="inline-flex items-center rounded-full bg-white border border-slate-200 shadow-xs px-1.5 py-0.5 text-xs"
                                    >
                                      {rx.emoji}
                                    </span>
                                  );
                                })}
                              </div>
                            )}
                            {!isLastInGroup && msg.is_edited && !msg.is_deleted && (
                              <div className="mt-1 px-1.5 text-[10px] italic text-slate-400">
                                Edited
                              </div>
                            )}
                            {isLastInGroup && (
                              <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-[11px] text-slate-400 px-1.5">
                                <span>
                                  {isOutbound ? msg.sender_name || "You" : detail.customer.display_name}
                                </span>
                                <span>•</span>
                                <span>{formatShortTime(msg.sent_at)}</span>
                                {msg.is_edited && !msg.is_deleted && (
                                  <span className="text-[10px] italic text-slate-400">Edited</span>
                                )}
                                {isOutbound && (
                                  <span
                                    className="inline-flex items-center"
                                    title={
                                      msg.status === "read"
                                        ? "Read"
                                        : msg.status === "delivered"
                                        ? "Delivered"
                                        : "Sent"
                                    }
                                  >
                                    {msg.status === "sent" ? (
                                      <Check className="h-3.5 w-3.5 text-slate-400" aria-label="Sent" />
                                    ) : (
                                      <CheckCheck
                                        className={`h-3.5 w-3.5 ${
                                          msg.status === "read" ? "text-sky-500" : "text-slate-400"
                                        }`}
                                        aria-label={msg.status === "read" ? "Read" : "Delivered"}
                                      />
                                    )}
                                  </span>
                                )}
                              </div>
                            )}
                          </div>
                        );
                      })}
                      <div ref={messagesEndRef} />
                    </div>
                  </div>
                  {showNewMessagesBanner && (
                    <button
                      type="button"
                      onClick={() => scrollToBottom("smooth")}
                      className="absolute bottom-3 left-1/2 -translate-x-1/2 inline-flex items-center gap-1.5 rounded-full bg-slate-900 text-white px-3 py-1.5 text-xs font-medium shadow-md hover:bg-slate-800 cursor-pointer"
                    >
                      <ArrowDown className="h-3.5 w-3.5" />
                      New messages
                    </button>
                  )}
                </div>

                {/* Fixed Bottom Reply Composer */}
                <MessageComposer
                  orgId={orgId}
                  sending={sending}
                  onSend={handleSendReply}
                />
              </>
            )}
          </section>

          {/* RIGHT COLUMN — Customer Details, Tags & Internal Notes */}
          <aside className="hidden xl:flex w-80 shrink-0 bg-white border-l border-slate-200 flex-col overflow-y-auto p-4 space-y-5">
            {detail ? (
              <>
                <div>
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-3">
                    Customer Profile
                  </h3>
                  <div className="space-y-2 text-sm">
                    <div className="flex items-center gap-3">
                      <CustomerAvatar
                        name={detail.customer.display_name}
                        avatarUrl={detail.customer.avatar_url}
                        size="lg"
                      />
                      <div className="min-w-0">
                        <p className="font-semibold text-slate-900 truncate">
                          {detail.customer.display_name}
                        </p>
                        {detail.conversation.customer_handle && (
                          <p className="text-xs text-slate-500 truncate">
                            {detail.conversation.customer_handle}
                          </p>
                        )}
                      </div>
                    </div>
                    {detail.customer.phone && (
                      <p className="text-xs text-slate-600 flex items-center gap-1.5">
                        <Phone className="h-3.5 w-3.5 text-slate-400" />
                        {detail.customer.phone}
                      </p>
                    )}
                    {detail.customer.email && (
                      <p className="text-xs text-slate-600 flex items-center gap-1.5">
                        <Mail className="h-3.5 w-3.5 text-slate-400" />
                        {detail.customer.email}
                      </p>
                    )}
                  </div>
                </div>

                <div className="pt-4 border-t border-slate-100">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-2.5">
                    Platform Identities
                  </h3>
                  <div className="space-y-2">
                    {detail.customer.identities.map((ident) => (
                      <div
                        key={ident.id}
                        className="rounded-lg bg-slate-50 border border-slate-100 p-2.5 text-xs space-y-1"
                      >
                        <ChannelBadge platform={ident.platform} />
                        <p className="font-mono text-[11px] text-slate-600 break-all">
                          ID: {ident.platform_user_id}
                        </p>
                        {ident.platform_username && (
                          <p className="text-slate-700">{ident.platform_username}</p>
                        )}
                      </div>
                    ))}
                  </div>
                </div>

                <div className="pt-4 border-t border-slate-100">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-2.5 flex items-center gap-1.5">
                    <Tag className="h-3.5 w-3.5" /> Tags
                  </h3>
                  <div className="flex flex-wrap gap-1.5 mb-2.5">
                    {detail.conversation.tags.map((t) => (
                      <span
                        key={t.id}
                        className="inline-flex items-center gap-1 rounded-full bg-indigo-50 text-indigo-700 border border-indigo-100 px-2.5 py-0.5 text-xs"
                      >
                        {t.name}
                        <button
                          onClick={() => handleRemoveTag(t.id)}
                          className="hover:text-rose-600 cursor-pointer"
                          aria-label={`Remove tag ${t.name}`}
                        >
                          <X className="h-3 w-3" />
                        </button>
                      </span>
                    ))}
                  </div>
                  <form onSubmit={handleAddTag} className="flex gap-1.5">
                    <input
                      type="text"
                      value={tagInput}
                      onChange={(e) => setTagInput(e.target.value)}
                      placeholder="Add tag..."
                      className="flex-1 rounded-md border border-slate-200 px-2.5 py-1 text-xs"
                    />
                    <button
                      type="submit"
                      className="rounded-md bg-slate-900 text-white px-2.5 py-1 text-xs font-medium cursor-pointer"
                    >
                      Add
                    </button>
                  </form>
                </div>

                <div className="pt-4 border-t border-slate-100">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-1 flex items-center gap-1.5">
                    <StickyNote className="h-3.5 w-3.5" /> Internal Notes
                  </h3>
                  <p className="text-[11px] text-slate-400 mb-2.5">
                    Visible to your team only — never sent to customers.
                  </p>
                  <form onSubmit={handleAddNote} className="space-y-2 mb-3">
                    <textarea
                      rows={2}
                      value={noteText}
                      onChange={(e) => setNoteText(e.target.value)}
                      placeholder="Add an internal note..."
                      className="w-full rounded-md border border-slate-200 px-2.5 py-1.5 text-xs resize-none"
                    />
                    <button
                      type="submit"
                      className="w-full rounded-md bg-amber-500 hover:bg-amber-600 text-white py-1.5 text-xs font-medium cursor-pointer"
                    >
                      Save internal note
                    </button>
                  </form>
                  <div className="space-y-2">
                    {detail.notes.map((n) => (
                      <div
                        key={n.id}
                        className="rounded-lg bg-amber-50/70 border border-amber-200/70 p-2.5 text-xs"
                      >
                        <p className="text-slate-800 whitespace-pre-wrap">{n.content}</p>
                        <p className="text-[10px] text-slate-500 mt-1">
                          {n.author_name || "Team"} • {formatShortTime(n.created_at)}
                        </p>
                      </div>
                    ))}
                  </div>
                </div>
              </>
            ) : (
              <p className="text-xs text-slate-400">No conversation selected.</p>
            )}
          </aside>
        </div>
      </div>
    </div>
  );
}
