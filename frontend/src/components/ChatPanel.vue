<script setup lang="ts">
import { computed, nextTick, reactive, ref, watch } from "vue";
import { epoch, start } from "../account";
import { attach, attached, chatRequest, clearAttached, detach, DRAG_TYPE, dragging, MAX_ATTACHED } from "../attach";
import { formatPrice } from "../api";
import { deleteThread, getThread, listThreads, newThreadId, sendMessage, splitCitations, toolLabel, type ChatMode, type CitedListing, type ThreadInfo } from "../chat";
import { t } from "../locale";
import { parseMarkdown } from "../markdown";

interface Message {
  role: "user" | "assistant";
  text: string;
  cited: Map<number, CitedListing>;
  failed?: boolean;
}
interface Session {
  threadId: string;
  messages: Message[];
  suggestions: string[];
  status: string;
  busy: boolean;
}

const modes = computed<{ id: ChatMode; label: string; intro: string; starters: string[] }[]>(() => [
  {
    id: "advisor",
    label: t("Doradca", "Advisor"),
    intro: t(
      "Zadam kilka krótkich pytań o budżet, pokoje i dzielnicę, a potem pokażę pasujące oferty.",
      "I’ll ask a few questions about your budget, rooms and neighborhood, then show matching listings.",
    ),
    starters: [t("Zacznij dobieranie mieszkania", "Help me find an apartment")],
  },
  {
    id: "chat",
    label: t("Rozmowa", "Chat"),
    intro: t(
      "Zapytaj o oferty z bazy: filtruj, porównuj, szukaj podobnych albo sprawdź ceny w dzielnicach.",
      "Ask about listings, compare offers, find similar apartments or check prices by district.",
    ),
    starters: [
      t("Gdzie jest najtaniej za m²?", "Where is the price per square metre lowest?"),
      t("Pokaż 2 pokoje z balkonem do 700 tys.", "Show 2-room apartments with a balcony under PLN 700,000."),
    ],
  },
]);

const open = ref(false);
const mode = ref<ChatMode>("advisor");
const draft = ref("");
const log = ref<HTMLElement | null>(null);
const sessions = reactive<Record<ChatMode, Session>>({
  advisor: { threadId: newThreadId(), messages: [], suggestions: [], status: "", busy: false },
  chat: { threadId: newThreadId(), messages: [], suggestions: [], status: "", busy: false },
});
const current = () => sessions[mode.value];
const modeInfo = () => modes.value.find((m) => m.id === mode.value)!;
const quickReplies = computed(() => current().messages.length ? current().suggestions : modeInfo().starters);

const over = ref(false); // a dragged card is over the chat
const history = ref<ThreadInfo[]>([]);
const showHistory = ref(false);
let restored = -1; // the epoch whose conversations are on screen

function fill(mode: ChatMode, thread: Awaited<ReturnType<typeof getThread>>) {
  Object.assign(sessions[mode], {
    threadId: thread.threadId,
    messages: thread.messages.map((m) => ({ role: m.role, text: m.text, cited: new Map(m.cited.map((l) => [l.id, l])) })),
    suggestions: thread.suggestions,
    status: "",
    busy: false,
  });
}

/** Brings back the latest conversation of each mode, so a reload or a new visit continues where it stopped. */
async function restore() {
  restored = epoch.value;
  for (const m of modes.value) Object.assign(sessions[m.id], { threadId: newThreadId(), messages: [], suggestions: [], status: "", busy: false });
  try {
    await start();
    history.value = await listThreads();
    await Promise.all(
      modes.value.map(async (m) => {
        const latest = history.value.find((t) => t.mode === m.id);
        if (!latest) return;
        const thread = await getThread(latest.threadId);
        if (!sessions[m.id].messages.length && !sessions[m.id].busy) fill(m.id, thread);
      }),
    );
  } catch {
    /* the panel works as an empty chat; sending reports the real problem */
  }
  scroll();
}

async function openPanel() {
  open.value = true;
  if (restored !== epoch.value) await restore();
}
// "Add to chat" on the favorites page: attached offers are a question about specific flats, so use the conversation mode.
watch(chatRequest, async () => {
  mode.value = "chat";
  showHistory.value = false;
  await openPanel();
  scroll();
});

function drop(event: DragEvent) {
  over.value = false;
  dragging.value = false;
  try {
    attach(JSON.parse(event.dataTransfer?.getData(DRAG_TYPE) || "[]"));
  } catch {
    /* not one of our cards; ignore */
  }
}
const allow = (event: DragEvent) => { if (event.dataTransfer?.types.includes(DRAG_TYPE)) { event.preventDefault(); over.value = true; } };
watch(epoch, () => {
  if (open.value) restore();
  else restored = -1;
});

async function openThread(info: ThreadInfo) {
  try {
    mode.value = info.mode;
    fill(info.mode, await getThread(info.threadId));
    showHistory.value = false;
    scroll();
  } catch {
    history.value = history.value.filter((t) => t.threadId !== info.threadId);
  }
}

async function removeThread(info: ThreadInfo) {
  await deleteThread(info.threadId).catch(() => undefined);
  history.value = history.value.filter((t) => t.threadId !== info.threadId);
  const session = sessions[info.mode];
  if (session.threadId === info.threadId) Object.assign(session, { threadId: newThreadId(), messages: [], suggestions: [], status: "", busy: false });
}

const scroll = () => nextTick(() => log.value?.scrollTo({ top: log.value.scrollHeight }));

async function send(text: string) {
  const session = current();
  const message = text.trim();
  if (!message || session.busy) return;
  const sent = mode.value;
  draft.value = "";
  session.suggestions = [];
  session.busy = true;
  session.status = "thinking";
  session.messages.push({ role: "user", text: message, cited: new Map() });
  const reply = reactive<Message>({ role: "assistant", text: "", cited: new Map() });
  session.messages.push(reply);
  scroll();
  try {
    const context = sent === "chat" ? attached.value.map((a) => a.id) : [];
    await sendMessage({ threadId: session.threadId, message, mode: sent, context }, (e) => {
      if (e.event === "token") {
        session.status = "";
        reply.text += e.data.text;
      } else if (e.event === "reset") {
        reply.text = "";
      } else if (e.event === "tool") {
        session.status = e.data.name;
      } else if (e.event === "suggestions") {
        session.suggestions = e.data.options;
      } else if (e.event === "citations") {
        reply.cited = new Map(e.data.listings.map((l) => [l.id, l]));
      } else if (e.event === "error") {
        reply.text ||= e.data.message;
        reply.failed = true;
      }
      scroll();
    });
  } catch (error) {
    // Keep what arrived, but say the answer is incomplete.
    const message = (error as Error).message;
    reply.text = reply.text && !reply.failed ? `${reply.text}\n\n${message}` : reply.text || message;
    reply.failed = true;
  } finally {
    session.busy = false;
    session.status = "";
    scroll();
    listThreads().then((t) => (history.value = t)).catch(() => undefined);
  }
}

function reset() {
  if (mode.value === "chat") clearAttached();
  const session = current();
  Object.assign(session, { threadId: newThreadId(), messages: [], suggestions: [], status: "", busy: false });
}
</script>

<template>
  <button v-if="!open" class="chat-launch primary" :class="{ target: dragging, over }" type="button" @click="openPanel" @dragover="allow" @dragleave="over = false" @drop.prevent="drop">
    {{ dragging ? t("Upuść, aby dodać do czatu", "Drop to add to the chat") : t("Asystent AI", "AI assistant") }}
  </button>
  <section v-else class="chat" :class="{ target: dragging, over }" :aria-label='t("Asystent AI", "AI assistant")' @dragover="allow" @dragleave="over = false" @drop.prevent="drop">
    <header>
      <div class="modes" role="radiogroup" :aria-label='t("Tryb asystenta", "Assistant mode")'>
        <button v-for="m in modes" :key="m.id" type="button" role="radio" :aria-checked="mode === m.id" :class="{ on: mode === m.id }" @click="mode = m.id">
          {{ m.label }}
        </button>
      </div>
      <button type="button" class="ghost small" :aria-expanded="showHistory" :disabled="!history.length" @click="showHistory = !showHistory">{{ t("Historia", "History") }}</button>
      <button type="button" class="ghost small" :disabled="!current().messages.length" @click="reset">{{ t("Od nowa", "Start over") }}</button>
      <button type="button" class="ghost small" :aria-label='t("Zamknij czat", "Close chat")' @click="open = false">×</button>
    </header>

    <ul v-if="showHistory" class="history" :aria-label='t("Poprzednie rozmowy", "Previous conversations")'>
      <li v-for="thread in history" :key="thread.threadId">
        <button type="button" class="open" :title="thread.title" @click="openThread(thread)"><small>{{ modes.find((m) => m.id === thread.mode)?.label }}</small> {{ thread.title }}</button>
        <button type="button" class="ghost small" :aria-label="`${t('Usuń rozmowę:', 'Delete conversation:')} ${thread.title}`" @click="removeThread(thread)">×</button>
      </li>
    </ul>
    <div v-else ref="log" class="log" role="log" aria-live="polite">
      <p v-if="!current().messages.length" class="intro">{{ modeInfo().intro }}</p>
      <div v-for="(m, i) in current().messages" :key="i" class="msg" :class="[m.role, { failed: m.failed }]">
        <p v-if="m.role === 'user'">{{ m.text }}</p>
        <template v-else>
          <component :is="block.list ? 'ul' : 'p'" v-for="(block, b) in parseMarkdown(m.text)" :key="b">
            <component :is="block.list ? 'li' : 'span'" v-for="(item, k) in block.items" :key="k">
              <component :is="part.bold ? 'strong' : 'span'" v-for="(part, p) in item" :key="p">
                <template v-for="(piece, q) in splitCitations(part.text)" :key="q">
                  <template v-if="'text' in piece">{{ piece.text }}</template>
                  <!-- Only offers that a tool really returned become links; any other [#id] is dropped. -->
                  <RouterLink v-else-if="m.cited.has(piece.id)" :to="{ name: 'detail', params: { id: piece.id } }" class="cite" :title="m.cited.get(piece.id)?.title">#{{ piece.id }}</RouterLink>
                </template>
              </component>
            </component>
          </component>
        </template>
      </div>
      <p v-if="current().status" class="status" role="status">{{ toolLabel(current().status) }}</p>
      <div v-if="!current().busy && quickReplies.length" class="chips" role="group" :aria-label='t("Szybkie odpowiedzi", "Quick replies")'>
        <button v-for="suggestion in quickReplies" :key="suggestion" type="button" class="ghost small" @click="send(suggestion)">
          {{ suggestion }}
        </button>
      </div>
    </div>

    <ul v-if="mode === 'chat' && attached.length" class="attached" :aria-label='t("Oferty dodane do rozmowy", "Offers added to the conversation")'>
      <li v-for="a in attached" :key="a.id">
        <span class="name" :title="a.title">{{ a.title }}</span>
        <small>{{ formatPrice(a.pricePln) }}</small>
        <button type="button" class="ghost small" :aria-label="`${t('Usuń z rozmowy:', 'Remove from the conversation:')} ${a.title}`" @click="detach(a.id)">×</button>
      </li>
      <li class="hint">{{ t(`Asystent dostaje te oferty jako kontekst (maks. ${MAX_ATTACHED}).`, `The assistant gets these offers as context (up to ${MAX_ATTACHED}).`) }}</li>
    </ul>
    <p v-if="dragging" class="dropzone" aria-hidden="true">{{ t("Upuść ofertę tutaj", "Drop the listing here") }}</p>
    <form @submit.prevent="send(draft)">
      <input v-model="draft" type="text" maxlength="1000" :placeholder='t("Napisz wiadomość…", "Write a message…")' :aria-label='t("Wiadomość", "Message")' :disabled="current().busy" />
      <button class="primary" type="submit" :disabled="current().busy || !draft.trim()">{{ t("Wyślij", "Send") }}</button>
    </form>
  </section>
</template>

<style scoped>
.chat-launch { position: fixed; right: 20px; bottom: 20px; z-index: 20; padding: 12px 20px; border-radius: 99px; box-shadow: 0 4px 16px rgba(17, 38, 45, 0.3); }
.chat { position: fixed; right: 20px; bottom: 20px; z-index: 20; width: min(440px, calc(100vw - 24px)); height: min(640px, calc(100vh - 40px)); display: flex; flex-direction: column; background: var(--panel); border: 1px solid var(--line); border-radius: 12px; box-shadow: 0 8px 32px rgba(17, 38, 45, 0.3); overflow: hidden; }
header { display: flex; gap: 6px; align-items: center; padding: 10px; background: var(--ink); }
.modes { display: flex; flex: 1; gap: 4px; }
.modes button { flex: 1; background: transparent; color: #cfdcdf; border-color: #36535b; padding: 6px 10px; }
.modes button.on { background: #fff; color: var(--ink); font-weight: 600; }
header .ghost { color: #fff; border-color: #36535b; }
.small { padding: 5px 10px; font-size: 0.85rem; }
.log { flex: 1; overflow-y: auto; padding: 12px; display: grid; gap: 10px; align-content: start; }
.intro, .status { margin: 0; color: var(--muted); font-size: 0.9rem; }
.msg { max-width: 92%; padding: 8px 12px; border-radius: 10px; font-size: 0.95rem; overflow-wrap: anywhere; }
.msg p { margin: 0 0 6px; }
.msg > :last-child { margin-bottom: 0; }
.msg ul { margin: 0 0 6px; padding-left: 1.2em; }
.msg.user { justify-self: end; background: var(--teal); color: #fff; }
.msg.assistant { background: #e6ecea; }
.msg.failed { background: #f6dcd6; color: #7d2a1d; }
.cite { color: var(--teal-dark); font-weight: 700; text-underline-offset: 3px; white-space: nowrap; }
.cite:hover { color: var(--ink); }
.history { flex: 1; overflow-y: auto; list-style: none; margin: 0; padding: 8px 12px; display: grid; grid-template-columns: minmax(0, 1fr); gap: 6px; align-content: start; }
.history li { display: flex; gap: 6px; }
.history .open { flex: 1; min-width: 0; text-align: left; background: var(--panel); border: 1px solid var(--line); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.history .open:hover { border-color: var(--teal); }
.history small { color: var(--muted); margin-right: 6px; }
.chat.target, .chat-launch.target { outline: 3px dashed var(--teal); outline-offset: 3px; }
.chat.over, .chat-launch.over { outline-color: var(--amber); }
.dropzone { margin: 0; padding: 10px; text-align: center; font-weight: 600; color: var(--teal-dark); background: #dcebec; border-top: 1px solid var(--line); }
.attached { list-style: none; margin: 0; padding: 8px 10px 0; display: flex; flex-wrap: wrap; gap: 6px; border-top: 1px solid var(--line); }
.attached li { display: flex; align-items: center; gap: 6px; max-width: 100%; background: #dcebec; border: 1px solid var(--teal); border-radius: 99px; padding: 0 4px 0 12px; font-size: 0.85rem; }
.attached .name { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 190px; }
.attached .ghost { padding: 0 8px; border: 0; }
.attached .hint { background: none; border: 0; padding: 0; color: var(--muted); font-size: 0.8rem; flex-basis: 100%; }
.chips { display: flex; flex-wrap: wrap; gap: 6px; }
form { display: flex; gap: 6px; padding: 10px; border-top: 1px solid var(--line); }
form input { flex: 1; min-width: 0; }
@media (max-width: 860px) { .chat { right: 12px; bottom: 12px; height: calc(100vh - 24px); } }
</style>
