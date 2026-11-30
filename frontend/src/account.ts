import { computed, ref } from "vue";
import * as api from "./api";
import { t, type Translation } from "./locale";

/** Who the browser is (a guest or an account) and which offers it saved. Shared by every component. */
export const me = ref<api.Me | null>(null);
export const favoriteIds = ref<Set<number>>(new Set());
const noticeMessage = ref<Translation | null>(null);
export const notice = computed(() => noticeMessage.value ? t(...noticeMessage.value) : "");
/** Raised whenever the user changes (login, logout), so the chat panel loads that user's conversations. */
export const epoch = ref(0);

let starting: Promise<void> | undefined;

async function load() {
  me.value = await api.startSession();
  favoriteIds.value = new Set((await api.getFavorites()).map((l) => l.id));
  noticeMessage.value = null;
}

/** Starts the session once; the server sets the httpOnly cookie. Safe to call again after a failure. */
export function start(): Promise<void> {
  starting ??= load().catch((e: Error) => {
    starting = undefined;
    noticeMessage.value = ["Nie udało się połączyć z kontem. Ulubione są chwilowo niedostępne.", "Could not connect to your account. Favorites are temporarily unavailable."];
    console.warn(e);
  });
  return starting;
}

async function reload() {
  starting = undefined;
  await start();
  epoch.value++;
}

export async function toggleFavorite(id: number) {
  await start();
  if (!me.value) return;
  const had = favoriteIds.value.has(id);
  const next = new Set(favoriteIds.value);
  if (had) next.delete(id);
  else next.add(id);
  favoriteIds.value = next; // optimistic: the heart changes at once
  try {
    await (had ? api.removeFavorite(id) : api.addFavorite(id));
    noticeMessage.value = null;
  } catch {
    const back = new Set(favoriteIds.value);
    if (had) back.add(id);
    else back.delete(id);
    favoriteIds.value = back;
    noticeMessage.value = ["Nie udało się zapisać zmiany. Spróbuj ponownie.", "Could not update favorites. Please try again."];
  }
}

export async function register(email: string, password: string) {
  me.value = await api.register(email, password);
  await reload();
}

export async function login(email: string, password: string) {
  me.value = await api.login(email, password);
  await reload();
}

export async function logout() {
  await api.logout();
  me.value = null;
  favoriteIds.value = new Set();
  await reload();
}
