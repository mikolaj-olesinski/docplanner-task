import { t, type Translation } from "./locale";

export type ChatMode = "advisor" | "chat";

export interface CitedListing {
  id: number;
  title: string;
  district: string | null;
  price_pln: number | null;
  area_m2: number | null;
  rooms: number | null;
  url: string;
}

/** A piece of an assistant answer, from the `render` tool. `offers` rows come from tool results, not from the model. */
export type OfferColumn = "price" | "area" | "rooms" | "district" | "price_m2";
export type ChatBlock =
  | { type: "text"; markdown: string }
  | { type: "bullets"; items: string[] }
  | { type: "numbered"; items: string[] }
  | { type: "table"; columns: string[]; rows: string[][] }
  | { type: "offers"; columns: OfferColumn[]; rows: (CitedListing & { price_m2: number | null })[] };

export type ChatEvent =
  | { event: "token"; data: { text: string } }
  | { event: "reset"; data: Record<string, never> }
  | { event: "tool"; data: { name: string } }
  | { event: "blocks"; data: { blocks: ChatBlock[] } }
  | { event: "suggestions"; data: { options: string[] } }
  | { event: "citations"; data: { listings: CitedListing[]; unverified: number[] } }
  | { event: "error"; data: { message: string } }
  | { event: "done"; data: Record<string, never> };

/** Parses one Server-Sent Events block ("event: x\ndata: {...}") */
export function parseEvent(block: string): ChatEvent | null {
  let event = "";
  let data = "";
  for (const line of block.split("\n")) {
    if (line.startsWith("event:")) event = line.slice(6).trim();
    else if (line.startsWith("data:")) data += line.slice(5).trim();
  }
  if (!event || !data) return null;
  try {
    return { event, data: JSON.parse(data) } as ChatEvent;
  } catch {
    return null;
  }
}

/** Sends one message and calls `onEvent` for every event of the answer as it arrives. */
export async function sendMessage(
  body: { threadId: string; message: string; mode: ChatMode; context?: number[] },
  onEvent: (e: ChatEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const response = await fetch("/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });
  if (!response.ok || !response.body) {
    const problem = await response.json().catch(() => null);
    if (response.status === 429) {
      throw new Error(t("Za dużo wiadomości. Poczekaj chwilę.", "Too many messages. Please wait."));
    }
    throw new Error(t(
      typeof problem?.detail === "string" ? problem.detail : "Asystent jest chwilowo niedostępny.",
      response.status === 401 ? "Your session has expired. Reload the page to use the assistant." : "The assistant is temporarily unavailable.",
    ));
  }
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  let finished = false;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += value;
    let end: number;
    while ((end = buffer.indexOf("\n\n")) >= 0) {
      const parsed = parseEvent(buffer.slice(0, end));
      buffer = buffer.slice(end + 2);
      if (parsed) {
        if (parsed.event === "done" || parsed.event === "error") finished = true;
        if (parsed.event === "error") {
          const message = parsed.data.message;
          parsed.data.message = t(message, message?.startsWith("Asystent potrzebował za wielu kroków")
            ? "The assistant took too many steps. Try asking a simpler question."
            : "The assistant is temporarily unavailable. Please try again.");
        }
        onEvent(parsed);
      }
    }
  }
  // A stream that ends without "done" was cut off; do not show a half answer as a finished one.
  if (!finished) throw new Error(t("Połączenie przerwane. Spróbuj ponownie.", "The connection was interrupted. Please try again."));
}

export interface ThreadInfo {
  threadId: string;
  mode: ChatMode;
  title: string;
  updatedAt: string;
}

export interface StoredMessage {
  role: "user" | "assistant";
  text: string;
  cited: CitedListing[];
  blocks?: ChatBlock[];
}

export interface StoredThread extends ThreadInfo {
  messages: StoredMessage[];
  suggestions: string[];
}

async function chatRequest<T>(method: string, path: string): Promise<T> {
  const response = await fetch(`/api/chat/${path}`, { method });
  if (!response.ok) throw new Error(t(`Czat odpowiedział ${response.status}.`, `Chat returned status ${response.status}.`));
  return response.status === 204 ? (undefined as T) : response.json();
}

export const listThreads = () => chatRequest<ThreadInfo[]>("GET", "threads");
export const getThread = (id: string) => chatRequest<StoredThread>("GET", `threads/${id}`);
export const deleteThread = (id: string) => chatRequest<void>("DELETE", `threads/${id}`);

export function newThreadId(): string {
  return crypto.randomUUID?.() ?? `t-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}

const TOOL_LABELS: Record<string, Translation> = {
  thinking: ["Myślę…", "Thinking…"],
  search_listings: ["Szukam ofert…", "Searching listings…"],
  get_listing: ["Sprawdzam ofertę…", "Checking the listing…"],
  get_listing_text: ["Czytam opis oferty…", "Reading the description…"],
  compare_listings: ["Porównuję oferty…", "Comparing listings…"],
  find_similar: ["Szukam podobnych ofert…", "Finding similar listings…"],
  price_stats: ["Liczę statystyki cen…", "Calculating prices…"],
  get_filters: ["Sprawdzam dostępne dzielnice…", "Checking available districts…"],
  set_profile: ["Zapisuję Twoje preferencje…", "Saving your preferences…"],
  render: ["Układam odpowiedź…", "Preparing the answer…"],
  get_my_favorites: ["Czytam Twoje ulubione…", "Checking your favorites…"],
  recommend_for_me: ["Dobieram oferty do Twoich ulubionych…", "Finding listings like your favorites…"],
};
export const toolLabel = (name: string) => t(...(TOOL_LABELS[name] ?? ["Pracuję…", "Working…"]));

const CITE = /\[#(\d+)\](?:\(\s*\/oferty\/\1\s*\))?/g;
export type Piece = { text: string } | { id: number };

/** Splits text into plain pieces and offer references, including Markdown links to the same ID. */
export function splitCitations(text: string): Piece[] {
  const pieces: Piece[] = [];
  let last = 0;
  for (const m of text.matchAll(CITE)) {
    if (m.index > last) pieces.push({ text: text.slice(last, m.index) });
    pieces.push({ id: Number(m[1]) });
    last = m.index + m[0].length;
  }
  if (last < text.length) pieces.push({ text: text.slice(last) });
  return pieces;
}
