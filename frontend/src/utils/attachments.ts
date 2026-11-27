import type { AttachedFile } from "../types";
import { formatBytes } from "./format";

export function buildPromptWithAttachments(prompt: string, files: AttachedFile[]): string {
  if (!files.length) return prompt;
  const blocks = files.map((f) => {
    if (f.previewText) {
      return `\n\n--- Attached file: ${f.name} ---\n${f.previewText}\n--- End of ${f.name} ---`;
    }
    return `\n\n[Attached file: ${f.name} (${formatBytes(f.size)}, type=${f.type}). File is attached in the UI; use its name if generating related outputs.]`;
  });
  return `${prompt}${blocks.join("")}`;
}
