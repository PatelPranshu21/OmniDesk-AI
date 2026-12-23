import { useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";

export type WsConnectionState = "connecting" | "connected" | "reconnecting" | "disconnected";

function buildWsUrl(orgId: string): string {
  const apiBase = import.meta.env.VITE_API_BASE_URL || "http://localhost:8001/api/v1";
  const wsBase = apiBase.replace(/^http/, "ws").replace(/\/$/, "");
  return `${wsBase}/ws/organizations/${orgId}`;
}

export function useInboxWebSocket(
  orgId: string | undefined,
  activeConversationId?: string | null
): WsConnectionState {
  const queryClient = useQueryClient();
  const [state, setState] = useState<WsConnectionState>("disconnected");
  const retryCountRef = useRef(0);
  const timerRef = useRef<number | null>(null);
  const pingRef = useRef<number | null>(null);
  const socketRef = useRef<WebSocket | null>(null);
  const activeConvRef = useRef<string | null>(activeConversationId ?? null);

  useEffect(() => {
    activeConvRef.current = activeConversationId ?? null;
    if (socketRef.current && socketRef.current.readyState === WebSocket.OPEN) {
      socketRef.current.send(
        JSON.stringify({
          type: "presence.active_conversation",
          conversation_id: activeConvRef.current,
        })
      );
    }
  }, [activeConversationId]);

  useEffect(() => {
    if (!orgId) {
      setState("disconnected");
      return;
    }

    let cancelled = false;
    let socket: WebSocket | null = null;

    const cleanupTimers = () => {
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current);
        timerRef.current = null;
      }
      if (pingRef.current !== null) {
        window.clearInterval(pingRef.current);
        pingRef.current = null;
      }
    };

    const connect = () => {
      if (cancelled) return;
      setState(retryCountRef.current > 0 ? "reconnecting" : "connecting");

      socket = new WebSocket(buildWsUrl(orgId));
      socketRef.current = socket;

      socket.onopen = () => {
        if (cancelled) return;
        retryCountRef.current = 0;
        setState("connected");
        if (socket && socket.readyState === WebSocket.OPEN) {
          socket.send(
            JSON.stringify({
              type: "presence.active_conversation",
              conversation_id: activeConvRef.current,
            })
          );
        }
        pingRef.current = window.setInterval(() => {
          if (socket && socket.readyState === WebSocket.OPEN) {
            socket.send("ping");
          }
        }, 25000);
      };

      socket.onmessage = (event) => {
        try {
          const payload = JSON.parse(event.data);
          if (
            payload.type === "message.created" ||
            payload.type === "message.status_updated" ||
            payload.type === "message.reaction_updated" ||
            payload.type === "message.edited" ||
            payload.type === "message.deleted" ||
            payload.type === "conversation.updated"
          ) {
            queryClient.invalidateQueries({ queryKey: ["conversations", orgId] });
            queryClient.invalidateQueries({ queryKey: ["analytics", orgId] });
            if (payload.conversation_id) {
              queryClient.invalidateQueries({
                queryKey: ["conversation-detail", orgId, payload.conversation_id],
              });
            }
          }
        } catch {
          // Ignore malformed payloads
        }
      };

      socket.onclose = () => {
        cleanupTimers();
        if (socketRef.current === socket) {
          socketRef.current = null;
        }
        if (cancelled) return;
        setState("reconnecting");
        const delay = Math.min(1000 * 2 ** retryCountRef.current, 15000);
        retryCountRef.current += 1;
        timerRef.current = window.setTimeout(connect, delay);
      };

      socket.onerror = () => {
        socket?.close();
      };
    };

    connect();

    return () => {
      cancelled = true;
      cleanupTimers();
      socket?.close();
      if (socketRef.current === socket) {
        socketRef.current = null;
      }
    };
  }, [orgId, queryClient]);

  return state;
}
