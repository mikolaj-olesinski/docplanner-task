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

export type ChatEvent =
  | { event: "token"; data: { text: string } }
  | { event: "reset"; data: Record<string, never> }
  | { event: "tool"; data: { name: string } }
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
  body: { threadId: string; message: string; mode: ChatMode },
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
    throw new Error(
      response.status === 429 ? "Za dużo wiadomości. Poczekaj chwilę." : (problem?.detail ?? "Asystent jest chwilowo niedostępny."),
    );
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
        onEvent(parsed);
      }
    }
  }
  // A stream that ends without "done" was cut off; do not show a half answer as a finished one.
  if (!finished) throw new Error("Połączenie przerwane. Spróbuj ponownie.");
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
}

export interface StoredThread extends ThreadInfo {
  messages: StoredMessage[];
  suggestions: string[];
}

async function chatRequest<T>(method: string, path: string): Promise<T> {
  const response = await fetch(`/api/chat/${path}`, { method });
  if (!response.ok) throw new Error(`Czat odpowiedział ${response.status}.`);
  return response.status === 204 ? (undefined as T) : response.json();
}

export const listThreads = () => chatRequest<ThreadInfo[]>("GET", "threads");
export const getThread = (id: string) => chatRequest<StoredThread>("GET", `threads/${id}`);
export const deleteThread = (id: string) => chatRequest<void>("DELETE", `threads/${id}`);

export function newThreadId(): string {
  return crypto.randomUUID?.() ?? `t-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}

const TOOL_LABELS: Record<string, string> = {
  search_listings: "Szukam ofert…",
  get_listing: "Sprawdzam ofertę…",
  get_listing_text: "Czytam opis oferty…",
  compare_listings: "Porównuję oferty…",
  find_similar: "Szukam podobnych ofert…",
  price_stats: "Liczę statystyki cen…",
  get_filters: "Sprawdzam dostępne dzielnice…",
  set_profile: "Zapisuję Twoje preferencje…",
  get_my_favorites: "Czytam Twoje ulubione…",
  recommend_for_me: "Dobieram oferty do Twoich ulubionych…",
};
export const toolLabel = (name: string) => TOOL_LABELS[name] ?? "Pracuję…";

const CITE = /\[#(\d+)\]/g;
export type Piece = { text: string } | { id: number };

/** Splits a text into plain pieces and offer references like [#12]. */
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
