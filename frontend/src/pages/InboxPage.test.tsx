import { describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import InboxPage, { shouldGroupMessages } from "./InboxPage";
import { apiUpdateConversationRead, type MessageOut } from "../lib/inboxApi";

vi.mock("../contexts/AuthContext", () => ({
  useAuth: () => ({
    user: { id: "u1", email: "owner@example.com", full_name: "Alice Owner" },
    activeOrg: { id: "org1", name: "Acme Support", slug: "acme", timezone: "UTC", role: "owner" },
    logout: vi.fn(),
  }),
}));

vi.mock("../hooks/useInboxWebSocket", () => ({
  useInboxWebSocket: () => "connected",
}));

vi.mock("../lib/inboxApi", () => {
  let c1Unread = 2;
  return {
    apiListConversations: vi.fn().mockImplementation(async () => ({
      items: [
        {
          id: "c1",
          channel_id: "ch1",
          platform: "whatsapp",
          channel_mode: "mock",
          customer_id: "cust1",
          customer_name: "Priya Sharma",
          customer_handle: "+91 98765 43210",
          customer_avatar_url: null,
          assigned_user_id: null,
          assigned_user_name: null,
          status: "open",
          unread_count: c1Unread,
          last_message_preview: "Hi! When does my order ship?",
          last_message_at: "2026-12-22T10:00:00Z",
          tags: [],
          created_at: "2026-12-22T09:00:00Z",
        },
        {
          id: "c2",
          channel_id: "ch2",
          platform: "instagram",
          channel_mode: "real",
          customer_id: "cust2",
          customer_name: "Rohan Verma",
          customer_handle: "@rohan",
          customer_avatar_url: null,
          assigned_user_id: null,
          assigned_user_name: null,
          status: "open",
          unread_count: 3,
          last_message_preview: "Reacted ❤️ to your message",
          last_message_at: "2026-12-22T09:50:00Z",
          tags: [],
          created_at: "2026-12-22T08:00:00Z",
        },
      ],
      total: 2,
      limit: 50,
      offset: 0,
    })),
    apiUpdateConversationRead: vi.fn().mockImplementation(async (_orgId: string, convId: string, unread: boolean) => {
      if (convId === "c1") c1Unread = unread ? 1 : 0;
      return { id: convId, unread_count: c1Unread };
    }),
    apiReactToMessage: vi.fn().mockResolvedValue([
      { id: "rx-owner-1", reactor_platform_id: "owner", reaction: "love", emoji: "❤️" },
    ]),
  apiGetConversationDetail: vi.fn().mockResolvedValue({
    conversation: {
      id: "c1",
      channel_id: "ch1",
      platform: "whatsapp",
      channel_mode: "mock",
      customer_id: "cust1",
      customer_name: "Priya Sharma",
      customer_handle: "+91 98765 43210",
      customer_avatar_url: null,
      assigned_user_id: null,
      assigned_user_name: null,
      status: "open",
      unread_count: 2,
      last_message_preview: "Hi! When does my order ship?",
      last_message_at: "2026-12-22T10:00:00Z",
      tags: [{ id: "t1", name: "VIP", color: "#6366f1" }],
      created_at: "2026-12-22T09:00:00Z",
    },
    customer: {
      id: "cust1",
      display_name: "Priya Sharma",
      email: "priya@example.com",
      phone: "+91 98765 43210",
      avatar_url: null,
      last_interaction_at: "2026-12-22T10:00:00Z",
      created_at: "2026-12-22T09:00:00Z",
      identities: [
        {
          id: "id1",
          platform: "whatsapp",
          platform_user_id: "wa_919876543210",
          platform_username: "+91 98765 43210",
          platform_display_name: "Priya Sharma",
        },
      ],
    },
    messages: [
      {
        id: "m1",
        conversation_id: "c1",
        channel_id: "ch1",
        sender_user_id: null,
        sender_name: null,
        platform_message_id: "mock_1",
        direction: "inbound",
        message_type: "text",
        content: "Hi! When does my order ship?",
        status: "received",
        is_mock: true,
        sent_at: "2026-12-22T10:00:00Z",
        created_at: "2026-12-22T10:00:00Z",
      },
      {
        id: "m2",
        conversation_id: "c1",
        channel_id: "ch1",
        sender_user_id: "u1",
        sender_name: "Alice Owner",
        platform_message_id: "ig_mid_sent",
        direction: "outbound",
        message_type: "text",
        content: "Checking now!",
        status: "sent",
        is_mock: false,
        sent_at: "2026-12-22T10:01:00Z",
        created_at: "2026-12-22T10:01:00Z",
      },
      {
        id: "m3",
        conversation_id: "c1",
        channel_id: "ch1",
        sender_user_id: "u1",
        sender_name: "Alice Owner",
        platform_message_id: "ig_mid_read",
        direction: "outbound",
        message_type: "text",
        content: "Shipped today!",
        status: "read",
        is_mock: false,
        sent_at: "2026-12-22T10:02:00Z",
        created_at: "2026-12-22T10:02:00Z",
      },
    ],
    notes: [],
  }),
  };
});

describe("InboxPage", () => {
  it("renders conversation list, message history, customer profile, and mock mode badge", async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <InboxPage />
        </MemoryRouter>
      </QueryClientProvider>
    );

    expect(screen.getAllByText("Unified Inbox").length).toBeGreaterThan(0);
    expect(screen.getByText("Live")).toBeTruthy();
    expect(await screen.findAllByText("Priya Sharma")).toBeTruthy();
    expect((await screen.findAllByText("Hi! When does my order ship?")).length).toBeGreaterThan(0);
    // m2 ("sent") and m3 ("read") are consecutive owner messages 1 minute apart,
    // so only the final message in the group displays the owner footer and Read tick.
    expect(screen.queryByLabelText("Sent")).toBeNull();
    expect(await screen.findByLabelText("Read")).toBeTruthy();
    const scrollEl = screen.getByTestId("messages-scroll-container");
    expect(within(scrollEl).getAllByText("Alice Owner").length).toBe(1);
    expect(await screen.findByText("VIP")).toBeTruthy();
    expect(await screen.findByText("priya@example.com")).toBeTruthy();

    // Opening c1 marks it read immediately while leaving c2's unread count (3) intact
    await waitFor(() => {
      expect(apiUpdateConversationRead).toHaveBeenCalledWith("org1", "c1", false);
    });
    expect(screen.queryByText("2")).toBeNull();
    expect(screen.getByText("3")).toBeTruthy();

    // Auto-scroll container exists and scrolls to bottom on load
    expect(scrollEl.scrollTop).toBe(scrollEl.scrollHeight);
  });

  it("groups consecutive messages from the same sender within 5 minutes and splits on sender change or time gap", () => {
    const base: MessageOut = {
      id: "m",
      conversation_id: "c1",
      channel_id: "ch1",
      sender_user_id: null,
      sender_name: null,
      platform_message_id: null,
      direction: "inbound",
      message_type: "text",
      content: "hi",
      status: "received",
      is_mock: false,
      sent_at: "2026-12-23T10:00:00Z",
      created_at: "2026-12-23T10:00:00Z",
    };

    // Consecutive customer messages within 5 minutes -> grouped
    expect(
      shouldGroupMessages(base, { ...base, id: "m2", sent_at: "2026-12-23T10:04:00Z" })
    ).toBe(true);

    // Same sender separated by > 5 minutes -> new group
    expect(
      shouldGroupMessages(base, { ...base, id: "m3", sent_at: "2026-12-23T10:06:00Z" })
    ).toBe(false);

    // Customer -> Owner transition -> new group
    expect(
      shouldGroupMessages(base, {
        ...base,
        id: "m4",
        direction: "outbound",
        sender_user_id: "u1",
        sent_at: "2026-12-23T10:01:00Z",
      })
    ).toBe(false);

    // Consecutive owner messages from same user within 5 minutes -> grouped
    const out1: MessageOut = {
      ...base,
      id: "o1",
      direction: "outbound",
      sender_user_id: "u1",
      sent_at: "2026-12-23T10:01:00Z",
    };
    expect(
      shouldGroupMessages(out1, { ...out1, id: "o2", sent_at: "2026-12-23T10:03:00Z" })
    ).toBe(true);
  });
});
