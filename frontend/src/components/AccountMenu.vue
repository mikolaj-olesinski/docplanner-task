<script setup lang="ts">
import { ref } from "vue";
import { favoriteIds, logout, me } from "../account";
import AuthDialog from "./AuthDialog.vue";

const dialog = ref(false);
</script>

<template>
  <nav class="account" aria-label="Konto">
    <RouterLink :to="{ name: 'own-listings' }" class="nav-link">Moje oferty</RouterLink>
    <RouterLink :to="{ name: 'favorites' }" class="nav-link">Ulubione<span v-if="favoriteIds.size" class="count">{{ favoriteIds.size }}</span></RouterLink>
    <template v-if="me">
      <span class="who" :title="me.isGuest ? 'Dane są zapisane tylko w tej przeglądarce, dopóki nie założysz konta.' : undefined">{{ me.email ?? "Gość" }}</span>
      <button v-if="me.isGuest" type="button" class="light" @click="dialog = true">Zaloguj się</button>
      <button v-else type="button" class="light" @click="logout">Wyloguj</button>
    </template>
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
</style>
