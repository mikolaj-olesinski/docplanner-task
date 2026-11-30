<script setup lang="ts">
import { nextTick, ref, watch } from "vue";
import { ApiError } from "../api";
import { login, register } from "../account";
import { t, type Translation } from "../locale";

const open = defineModel<boolean>({ required: true });
const dialog = ref<HTMLDialogElement | null>(null);
const mode = ref<"login" | "register">("register");
const email = ref("");
const password = ref("");
const error = ref<Translation | null>(null);
const busy = ref(false);

watch(open, async (value) => {
  await nextTick();
  if (value && !dialog.value?.open) {
    error.value = null;
    password.value = "";
    dialog.value?.showModal();
  } else if (!value && dialog.value?.open) {
    dialog.value.close();
  }
});

async function submit() {
  busy.value = true;
  error.value = null;
  try {
    await (mode.value === "register" ? register : login)(email.value.trim(), password.value);
    password.value = "";
    open.value = false;
  } catch (e) {
    error.value =
      e instanceof ApiError && e.status === 400
        ? ["Podaj poprawny adres e-mail i hasło (co najmniej 8 znaków).", "Enter a valid email and a password of at least 8 characters."]
        : e instanceof ApiError && e.status === 401
          ? ["Nieprawidłowy e-mail lub hasło.", "Incorrect email or password."]
          : e instanceof ApiError && e.status === 409
            ? ["Konto z tym adresem już istnieje. Zaloguj się.", "An account already exists for this email. Sign in."]
            : ["Nie udało się. Spróbuj ponownie.", "Something went wrong. Please try again."];
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <dialog ref="dialog" class="auth" aria-labelledby="auth-title" @close="open = false">
    <form @submit.prevent="submit">
      <div class="head">
        <h2 id="auth-title">{{ mode === "register" ? t("Załóż konto", "Create account") : t("Zaloguj się", "Sign in") }}</h2>
        <button type="button" class="ghost" :aria-label='t("Zamknij", "Close")' @click="open = false">×</button>
      </div>
      <div class="tabs" role="radiogroup" :aria-label='t("Rodzaj formularza", "Account action")'>
        <button type="button" role="radio" :aria-checked="mode === 'register'" :class="{ on: mode === 'register' }" @click="mode = 'register'">{{ t("Nowe konto", "New account") }}</button>
        <button type="button" role="radio" :aria-checked="mode === 'login'" :class="{ on: mode === 'login' }" @click="mode = 'login'">{{ t("Mam konto", "Existing account") }}</button>
      </div>
      <p class="muted">
        <template v-if="mode === 'register'">{{ t("Ulubione i rozmowy z asystentem, które masz teraz, zostaną przy koncie.", "Your saved favorites and chats will be linked to this account.") }}</template>
        <template v-else>{{ t("Ulubione zapisane w tej przeglądarce dołączą do Twojego konta.", "Favorites saved in this browser will be added to your account.") }}</template>
      </p>
      <label>{{ t("E-mail", "Email") }} <input v-model="email" type="email" autocomplete="email" required maxlength="254" /></label>
      <label>{{ t("Hasło", "Password") }} <input v-model="password" type="password" :autocomplete="mode === 'register' ? 'new-password' : 'current-password'" required minlength="8" maxlength="128" /></label>
      <p v-if="error" class="error" role="alert">{{ t(...error) }}</p>
      <button class="primary" type="submit" :disabled="busy">{{ mode === "register" ? t("Załóż konto", "Create account") : t("Zaloguj się", "Sign in") }}</button>
    </form>
  </dialog>
</template>

<style scoped>
.auth { width: min(420px, calc(100vw - 32px)); border: 1px solid var(--line); border-radius: 12px; padding: 0; background: var(--panel); color: var(--ink); }
.auth::backdrop { background: rgba(17, 38, 45, 0.55); }
form { display: grid; gap: 12px; padding: 20px; }
.head { display: flex; justify-content: space-between; align-items: center; }
.tabs { display: flex; gap: 4px; }
.tabs button { flex: 1; background: transparent; border-color: var(--line); }
.tabs button.on { background: var(--ink); color: #fff; }
label { display: grid; gap: 4px; font-size: 0.9rem; color: var(--muted); }
.muted { margin: 0; color: var(--muted); font-size: 0.9rem; }
.error { margin: 0; color: #7d2a1d; background: #f6dcd6; padding: 8px 12px; border-radius: 6px; }
</style>
