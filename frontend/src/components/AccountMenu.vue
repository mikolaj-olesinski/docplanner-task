<script setup lang="ts">
import { ref } from "vue";
import { favoriteIds, logout, me } from "../account";
import { locale, setLocale, t } from "../locale";
import AuthDialog from "./AuthDialog.vue";

const dialog = ref(false);
</script>

<template>
  <nav class="account" :aria-label='t("Konto", "Account")'>
    <RouterLink :to="{ name: 'own-listings' }" class="nav-link">{{ t("Moje oferty", "My listings") }}</RouterLink>
    <RouterLink :to="{ name: 'favorites' }" class="nav-link">{{ t("Ulubione", "Favorites") }}<span v-if="favoriteIds.size" class="count">{{ favoriteIds.size }}</span></RouterLink>
    <template v-if="me">
      <span class="who" :title="me.isGuest ? t('Dane są zapisane tylko w tej przeglądarce, dopóki nie założysz konta.', 'Your data is saved in this browser until you create an account.') : undefined">{{ me.email ?? t("Gość", "Guest") }}</span>
      <button v-if="me.isGuest" type="button" class="light" @click="dialog = true">{{ t("Zaloguj się", "Sign in") }}</button>
      <button v-else type="button" class="light" @click="logout">{{ t("Wyloguj", "Sign out") }}</button>
    </template>
    <div class="language" role="group" :aria-label='t("Język", "Language")'>
      <button type="button" class="light" lang="pl" aria-label="Polski" :aria-pressed="locale === 'pl'" @click="setLocale('pl')">PL</button>
      <button type="button" class="light" lang="en" aria-label="English" :aria-pressed="locale === 'en'" @click="setLocale('en')">EN</button>
    </div>
    <AuthDialog v-model="dialog" />
  </nav>
</template>

<style scoped>
.account { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; justify-content: flex-end; }
.nav-link { color: #fff; text-decoration: none; font-weight: 600; }
.nav-link:hover { text-decoration: underline; }
.count { margin-left: 6px; padding: 0 8px; border-radius: 99px; background: var(--amber); color: #fff; font-size: 0.8rem; }
.who { color: #9fb0b4; font-size: 0.9rem; max-width: 22ch; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.light { background: transparent; color: #fff; border-color: #36535b; padding: 6px 12px; }
.light:hover { border-color: #9fc3c8; }
.language { display: flex; gap: 2px; padding: 2px; border: 1px solid #36535b; border-radius: 8px; }
.language button { min-width: 36px; min-height: 32px; padding: 4px 6px; border-color: transparent; font-size: 0.8rem; }
.language button[aria-pressed="true"] { background: #d8eded; color: var(--ink); font-weight: 700; }
</style>
