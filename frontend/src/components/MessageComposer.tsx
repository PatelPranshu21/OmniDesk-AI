import { useRef, useState, type ChangeEvent, type FormEvent, type KeyboardEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  FileText,
  Package,
  Paperclip,
  Plus,
  Send,
  Smile,
  Trash2,
  X,
  Zap,
} from "lucide-react";
import {
  apiCreateQuickReply,
  apiCreateTemplate,
  apiDeleteQuickReply,
  apiDeleteTemplate,
  apiListQuickReplies,
  apiListTemplates,
} from "../lib/composerApi";

const EMOJI_LIST = [
  "😀", "😃", "😄", "😊", "😉", "😍", "🥰", "😎",
  "🙏", "👍", "👏", "🙌", "🤝", "👋", "🎉", "✨",
  "❤️", "💙", "💚", "🔥", "⭐", "✅", "⚡", "📦",
  "🚚", "💳", "🧾", "📞", "💬", "📅", "⏰", "📍",
  "😅", "🤔", "😮", "😢", "😔", "🙇", "💡", "🛠️",
];

const ALLOWED_TYPES = new Set([
  "image/png",
  "image/jpeg",
  "image/webp",
  "application/pdf",
  "text/plain",
]);
const MAX_FILE_SIZE = 5 * 1024 * 1024; // 5 MB

type OpenPanel = "none" | "emoji" | "quick" | "template";

interface MessageComposerProps {
  orgId: string;
  sending: boolean;
  onSend: (text: string, attachment: File | null) => Promise<void>;
}

export default function MessageComposer({ orgId, sending, onSend }: MessageComposerProps) {
  const queryClient = useQueryClient();
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const [text, setText] = useState("");
  const [openPanel, setOpenPanel] = useState<OpenPanel>("none");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [filePreviewUrl, setFilePreviewUrl] = useState<string | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);

  // Quick reply creation form
  const [showNewQuick, setShowNewQuick] = useState(false);
  const [qrShortcut, setQrShortcut] = useState("");
  const [qrTitle, setQrTitle] = useState("");
  const [qrContent, setQrContent] = useState("");

  // Template creation form
  const [showNewTemplate, setShowNewTemplate] = useState(false);
  const [tplName, setTplName] = useState("");
  const [tplCategory, setTplCategory] = useState("support");
  const [tplContent, setTplContent] = useState("");

  const { data: quickReplies = [] } = useQuery({
    queryKey: ["quick-replies", orgId],
    queryFn: () => apiListQuickReplies(orgId),
    enabled: Boolean(orgId) && openPanel === "quick",
  });

  const { data: templates = [] } = useQuery({
    queryKey: ["templates", orgId],
    queryFn: () => apiListTemplates(orgId),
    enabled: Boolean(orgId) && openPanel === "template",
  });

  const insertAtCursor = (snippet: string) => {
    const el = textareaRef.current;
    if (!el) {
      setText((prev) => prev + snippet);
      return;
    }
    const start = el.selectionStart ?? text.length;
    const end = el.selectionEnd ?? text.length;
    const next = text.slice(0, start) + snippet + text.slice(end);
    setText(next);
    requestAnimationFrame(() => {
      el.focus();
      const pos = start + snippet.length;
      el.setSelectionRange(pos, pos);
    });
  };

  const handleFileChange = (e: ChangeEvent<HTMLInputElement>) => {
    setFileError(null);
    const file = e.target.files?.[0];
    if (!file) return;

    if (!ALLOWED_TYPES.has(file.type)) {
      setFileError("Unsupported file type. Allowed: PNG, JPEG, WEBP, PDF, TXT.");
      e.target.value = "";
      return;
    }
    if (file.size > MAX_FILE_SIZE) {
      setFileError("File exceeds 5 MB limit.");
      e.target.value = "";
      return;
    }

    if (filePreviewUrl) {
      URL.revokeObjectURL(filePreviewUrl);
    }
    setSelectedFile(file);
    if (file.type.startsWith("image/")) {
      setFilePreviewUrl(URL.createObjectURL(file));
    } else {
      setFilePreviewUrl(null);
    }
    e.target.value = "";
  };

  const clearAttachment = () => {
    if (filePreviewUrl) {
      URL.revokeObjectURL(filePreviewUrl);
    }
    setSelectedFile(null);
    setFilePreviewUrl(null);
    setFileError(null);
  };

  const handleSubmitSend = async () => {
    const trimmed = text.trim();
    if ((!trimmed && !selectedFile) || sending) return;
    const body = trimmed || (selectedFile ? `Sent attachment: ${selectedFile.name}` : "");
    const fileToSend = selectedFile;
    setText("");
    clearAttachment();
    setOpenPanel("none");
    await onSend(body, fileToSend);
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      void handleSubmitSend();
    }
  };

  const handleCreateQuickReply = async (e: FormEvent) => {
    e.preventDefault();
    if (!qrShortcut.trim() || !qrTitle.trim() || !qrContent.trim()) return;
    await apiCreateQuickReply(orgId, {
      shortcut: qrShortcut.trim(),
      title: qrTitle.trim(),
      content: qrContent.trim(),
    });
    setQrShortcut("");
    setQrTitle("");
    setQrContent("");
    setShowNewQuick(false);
    queryClient.invalidateQueries({ queryKey: ["quick-replies", orgId] });
  };

  const handleCreateTemplate = async (e: FormEvent) => {
    e.preventDefault();
    if (!tplName.trim() || !tplContent.trim()) return;
    await apiCreateTemplate(orgId, {
      name: tplName.trim(),
      category: tplCategory.trim() || "general",
      content: tplContent.trim(),
    });
    setTplName("");
    setTplCategory("support");
    setTplContent("");
    setShowNewTemplate(false);
    queryClient.invalidateQueries({ queryKey: ["templates", orgId] });
  };

  const togglePanel = (panel: OpenPanel) => {
    setOpenPanel((prev) => (prev === panel ? "none" : panel));
  };

  return (
    <div className="relative shrink-0 bg-white border-t border-slate-200 px-3 py-2.5">
      {/* Popover: Emoji Picker */}
      {openPanel === "emoji" && (
        <div className="absolute bottom-full left-3 mb-2 z-30 w-72 rounded-xl border border-slate-200 bg-white p-3 shadow-lg">
          <div className="flex items-center justify-between mb-2">
            <span className="text-xs font-semibold text-slate-700">Emojis</span>
            <button
              type="button"
              onClick={() => setOpenPanel("none")}
              className="text-slate-400 hover:text-slate-600 cursor-pointer"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
          <div className="grid grid-cols-8 gap-1">
            {EMOJI_LIST.map((emoji) => (
              <button
                key={emoji}
                type="button"
                onClick={() => insertAtCursor(emoji)}
                className="h-8 w-8 flex items-center justify-center rounded-md hover:bg-slate-100 text-lg cursor-pointer"
              >
                {emoji}
              </button>
            ))}
          </div>
        </div>
      )}

      {/* Popover: Quick Replies */}
      {openPanel === "quick" && (
        <div className="absolute bottom-full left-3 mb-2 z-30 w-80 max-h-80 overflow-y-auto rounded-xl border border-slate-200 bg-white p-3 shadow-lg space-y-2.5">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-700">Quick Replies</span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setShowNewQuick((v) => !v)}
                className="inline-flex items-center gap-1 text-[11px] font-medium text-indigo-600 hover:text-indigo-800 cursor-pointer"
              >
                <Plus className="h-3 w-3" />
                Manage / Add
              </button>
              <button
                type="button"
                onClick={() => setOpenPanel("none")}
                className="text-slate-400 hover:text-slate-600 cursor-pointer"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>

          {showNewQuick && (
            <form onSubmit={handleCreateQuickReply} className="space-y-1.5 rounded-lg bg-slate-50 p-2 border border-slate-200 text-xs">
              <div className="flex gap-1.5">
                <input
                  type="text"
                  required
                  value={qrShortcut}
                  onChange={(e) => setQrShortcut(e.target.value)}
                  placeholder="/shortcut"
                  className="w-24 rounded border border-slate-300 px-2 py-1 text-xs bg-white"
                />
                <input
                  type="text"
                  required
                  value={qrTitle}
                  onChange={(e) => setQrTitle(e.target.value)}
                  placeholder="Title"
                  className="flex-1 rounded border border-slate-300 px-2 py-1 text-xs bg-white"
                />
              </div>
              <textarea
                rows={2}
                required
                value={qrContent}
                onChange={(e) => setQrContent(e.target.value)}
                placeholder="Quick reply text..."
                className="w-full rounded border border-slate-300 px-2 py-1 text-xs bg-white resize-none"
              />
              <button
                type="submit"
                className="w-full rounded bg-slate-900 text-white py-1 text-xs font-medium cursor-pointer"
              >
                Save Quick Reply
              </button>
            </form>
          )}

          <div className="divide-y divide-slate-100">
            {quickReplies.map((qr) => (
              <div key={qr.id} className="py-2 flex items-start justify-between gap-2">
                <button
                  type="button"
                  onClick={() => {
                    insertAtCursor(qr.content);
                    setOpenPanel("none");
                  }}
                  className="flex-1 text-left hover:bg-slate-50 rounded p-1 cursor-pointer"
                >
                  <div className="flex items-center gap-1.5">
                    <span className="font-mono text-[10px] bg-slate-100 text-slate-600 px-1.5 py-0.5 rounded">
                      {qr.shortcut}
                    </span>
                    <span className="text-xs font-medium text-slate-900">{qr.title}</span>
                  </div>
                  <p className="text-[11px] text-slate-500 line-clamp-2 mt-0.5">{qr.content}</p>
                </button>
                <button
                  type="button"
                  title="Delete quick reply"
                  onClick={async () => {
                    await apiDeleteQuickReply(orgId, qr.id);
                    queryClient.invalidateQueries({ queryKey: ["quick-replies", orgId] });
                  }}
                  className="text-slate-400 hover:text-rose-600 p-1 cursor-pointer"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Popover: Message Templates */}
      {openPanel === "template" && (
        <div className="absolute bottom-full left-3 mb-2 z-30 w-84 max-h-80 overflow-y-auto rounded-xl border border-slate-200 bg-white p-3 shadow-lg space-y-2.5">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-700">Message Templates</span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setShowNewTemplate((v) => !v)}
                className="inline-flex items-center gap-1 text-[11px] font-medium text-indigo-600 hover:text-indigo-800 cursor-pointer"
              >
                <Plus className="h-3 w-3" />
                New Template
              </button>
              <button
                type="button"
                onClick={() => setOpenPanel("none")}
                className="text-slate-400 hover:text-slate-600 cursor-pointer"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>

          {showNewTemplate && (
            <form onSubmit={handleCreateTemplate} className="space-y-1.5 rounded-lg bg-slate-50 p-2 border border-slate-200 text-xs">
              <div className="flex gap-1.5">
                <input
                  type="text"
                  required
                  value={tplName}
                  onChange={(e) => setTplName(e.target.value)}
                  placeholder="Template name"
                  className="flex-1 rounded border border-slate-300 px-2 py-1 text-xs bg-white"
                />
                <select
                  value={tplCategory}
                  onChange={(e) => setTplCategory(e.target.value)}
                  className="rounded border border-slate-300 px-2 py-1 text-xs bg-white"
                >
                  <option value="support">Support</option>
                  <option value="shipping">Shipping</option>
                  <option value="billing">Billing</option>
                  <option value="general">General</option>
                </select>
              </div>
              <textarea
                rows={2}
                required
                value={tplContent}
                onChange={(e) => setTplContent(e.target.value)}
                placeholder="Template message content..."
                className="w-full rounded border border-slate-300 px-2 py-1 text-xs bg-white resize-none"
              />
              <button
                type="submit"
                className="w-full rounded bg-slate-900 text-white py-1 text-xs font-medium cursor-pointer"
              >
                Save Template
              </button>
            </form>
          )}

          <div className="divide-y divide-slate-100">
            {templates.map((tpl) => (
              <div key={tpl.id} className="py-2 flex items-start justify-between gap-2">
                <button
                  type="button"
                  onClick={() => {
                    insertAtCursor(tpl.content);
                    setOpenPanel("none");
                  }}
                  className="flex-1 text-left hover:bg-slate-50 rounded p-1 cursor-pointer"
                >
                  <div className="flex items-center gap-1.5">
                    <span className="text-xs font-medium text-slate-900">{tpl.name}</span>
                    <span className="rounded-full bg-indigo-50 text-indigo-700 px-1.5 py-0.5 text-[10px] capitalize">
                      {tpl.category}
                    </span>
                  </div>
                  <p className="text-[11px] text-slate-500 line-clamp-2 mt-0.5">{tpl.content}</p>
                </button>
                <button
                  type="button"
                  title="Delete template"
                  onClick={async () => {
                    await apiDeleteTemplate(orgId, tpl.id);
                    queryClient.invalidateQueries({ queryKey: ["templates", orgId] });
                  }}
                  className="text-slate-400 hover:text-rose-600 p-1 cursor-pointer"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Attachment Preview / Error */}
      {fileError && (
        <div className="mb-2 flex items-center justify-between rounded-lg bg-rose-50 border border-rose-200 px-3 py-1.5 text-xs text-rose-700">
          <span>{fileError}</span>
          <button type="button" onClick={() => setFileError(null)} className="cursor-pointer">
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {selectedFile && (
        <div className="mb-2 inline-flex items-center gap-2.5 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-xs">
          {filePreviewUrl ? (
            <img
              src={filePreviewUrl}
              alt={selectedFile.name}
              className="h-10 w-10 rounded object-cover border border-slate-200"
            />
          ) : (
            <div className="h-9 w-9 rounded bg-slate-200 flex items-center justify-center text-slate-600">
              <FileText className="h-4 w-4" />
            </div>
          )}
          <div className="min-w-0">
            <p className="font-medium text-slate-800 truncate max-w-[180px]">{selectedFile.name}</p>
            <p className="text-[10px] text-slate-500">
              {(selectedFile.size / 1024).toFixed(1)} KB
            </p>
          </div>
          <button
            type="button"
            onClick={clearAttachment}
            title="Remove attachment"
            className="text-slate-400 hover:text-rose-600 cursor-pointer"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      )}

      {/* Main Composer Box */}
      <div className="rounded-xl border border-slate-300 bg-white focus-within:ring-2 focus-within:ring-indigo-500 focus-within:border-indigo-500">
        <textarea
          ref={textareaRef}
          rows={2}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder="Write a reply... (Enter to send, Shift+Enter for new line)"
          className="w-full resize-none rounded-t-xl px-3.5 pt-2.5 pb-1 text-sm focus:outline-none bg-transparent"
        />

        {/* Bottom Toolbar */}
        <div className="flex items-center justify-between px-2.5 py-1.5 border-t border-slate-100">
          <div className="flex items-center gap-1">
            <button
              type="button"
              title="Emoji picker"
              aria-label="Emoji picker"
              onClick={() => togglePanel("emoji")}
              className={`p-1.5 rounded-lg transition-colors cursor-pointer ${
                openPanel === "emoji"
                  ? "bg-indigo-50 text-indigo-600"
                  : "text-slate-500 hover:bg-slate-100 hover:text-slate-800"
              }`}
            >
              <Smile className="h-4 w-4" />
            </button>
            <button
              type="button"
              title="Quick replies"
              aria-label="Quick replies"
              onClick={() => togglePanel("quick")}
              className={`p-1.5 rounded-lg transition-colors cursor-pointer ${
                openPanel === "quick"
                  ? "bg-indigo-50 text-indigo-600"
                  : "text-slate-500 hover:bg-slate-100 hover:text-slate-800"
              }`}
            >
              <Zap className="h-4 w-4" />
            </button>
            <button
              type="button"
              title="Message templates"
              aria-label="Message templates"
              onClick={() => togglePanel("template")}
              className={`p-1.5 rounded-lg transition-colors cursor-pointer ${
                openPanel === "template"
                  ? "bg-indigo-50 text-indigo-600"
                  : "text-slate-500 hover:bg-slate-100 hover:text-slate-800"
              }`}
            >
              <Package className="h-4 w-4" />
            </button>
            <button
              type="button"
              title="Attach image, PDF, or document"
              aria-label="Attach file"
              onClick={() => fileInputRef.current?.click()}
              className="p-1.5 rounded-lg text-slate-500 hover:bg-slate-100 hover:text-slate-800 transition-colors cursor-pointer"
            >
              <Paperclip className="h-4 w-4" />
            </button>
            <input
              ref={fileInputRef}
              type="file"
              accept=".png,.jpg,.jpeg,.webp,.pdf,.txt"
              onChange={handleFileChange}
              className="hidden"
            />
          </div>

          <button
            type="button"
            onClick={handleSubmitSend}
            disabled={(!text.trim() && !selectedFile) || sending}
            className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 disabled:opacity-40 text-white px-3.5 py-1.5 text-xs font-medium transition-colors cursor-pointer"
          >
            <Send className="h-3.5 w-3.5" />
            Send
          </button>
        </div>
      </div>
    </div>
  );
}
