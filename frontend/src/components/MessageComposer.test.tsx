import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import MessageComposer from "./MessageComposer";

vi.mock("../lib/composerApi", () => ({
  apiListQuickReplies: vi.fn().mockResolvedValue([
    {
      id: "qr1",
      shortcut: "/hello",
      title: "Warm Greeting",
      content: "Hi! How can we help you today?",
      created_at: "2026-12-22T10:00:00Z",
    },
  ]),
  apiListTemplates: vi.fn().mockResolvedValue([
    {
      id: "tpl1",
      name: "Order Shipped",
      category: "shipping",
      content: "Your order has been shipped!",
      created_at: "2026-12-22T10:00:00Z",
    },
  ]),
}));

describe("MessageComposer", () => {
  it("inserts emojis, quick replies, and templates into the input", async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const onSend = vi.fn().mockResolvedValue(undefined);

    render(
      <QueryClientProvider client={qc}>
        <MessageComposer orgId="org1" sending={false} onSend={onSend} />
      </QueryClientProvider>
    );

    const textarea = screen.getByPlaceholderText(/Write a reply/i) as HTMLTextAreaElement;
    fireEvent.change(textarea, { target: { value: "Hello " } });

    // Open emoji picker and insert an emoji
    fireEvent.click(screen.getByLabelText("Emoji picker"));
    fireEvent.click(screen.getByText("😀"));
    expect(textarea.value).toContain("😀");

    // Open quick replies and insert one
    fireEvent.click(screen.getByLabelText("Quick replies"));
    fireEvent.click(await screen.findByText("Warm Greeting"));
    expect(textarea.value).toContain("Hi! How can we help you today?");

    // Open templates and insert one
    fireEvent.click(screen.getByLabelText("Message templates"));
    fireEvent.click(await screen.findByText("Order Shipped"));
    expect(textarea.value).toContain("Your order has been shipped!");
  });
});
