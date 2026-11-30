<script setup lang="ts">
import { ref } from "vue";
import { t } from "../locale";

const KEY = "cookie-notice-seen";
function seen() {
  try {
    return localStorage.getItem(KEY) === "1";
  } catch {
    return false;
  }
}
const visible = ref(!seen());
function dismiss() {
  visible.value = false;
  try {
    localStorage.setItem(KEY, "1");
  } catch {
    /* the notice simply shows again next time */
  }
}
</script>

<template>
  <aside v-if="visible" class="cookies" role="region" :aria-label='t("Informacja o ciasteczkach", "Cookie notice")'>
    <p>
      {{ t(
        "Używamy jednego ciasteczka sesji. Dzięki niemu pamiętamy Twoje ulubione oferty i rozmowy z asystentem. Jest niedostępne dla skryptów, a reklamowych ani analitycznych ciasteczek nie ma.",
        "We use one session cookie to remember your favorites and chats. Scripts cannot access it. We use no advertising or analytics cookies.",
      ) }}
    </p>
    <button type="button" class="primary" @click="dismiss">{{ t("Rozumiem", "Got it") }}</button>
  </aside>
</template>

<style scoped>
.cookies { position: fixed; left: 20px; bottom: 20px; z-index: 15; width: min(520px, calc(100vw - 190px)); display: flex; gap: 14px; align-items: center; padding: 12px 16px; background: var(--ink); color: #e6eeee; border-radius: 12px; box-shadow: 0 4px 16px rgba(17, 38, 45, 0.3); font-size: 0.9rem; }
.cookies p { margin: 0; }
.cookies button { flex: none; background: #fff; color: var(--ink); }
@media (max-width: 860px) { .cookies { left: 12px; right: 12px; width: auto; bottom: 72px; } }
</style>
