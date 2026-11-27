import type { Message } from "../types";

export interface OutlineItem {
  anchorId: string;
  label: string;
  index: number;
}

export function messageAnchorId(message: Message, index: number): string {
  if (message.id != null) return `msg-${message.id}`;
  return `msg-i-${index}`;
}

export function buildOutline(messages: Message[]): OutlineItem[] {
  return messages
    .map((m, index) => ({ m, index }))
    .filter(({ m }) => m.sender === "user")
    .map(({ m, index }) => ({
      anchorId: messageAnchorId(m, index),
      index,
      label: (m.content || "Untitled").replace(/\s+/g, " ").trim().slice(0, 90),
    }));
}
