<script setup lang="ts">
import { computed, nextTick, ref, watch, watchEffect } from "vue";
import { favoriteIds, me, notice, start } from "../account";
import {
  ApiError, deleteOwnListing, getListing, getOwnListings, publishListing, updateOwnListing,
  type ManualListingInput, type OwnListing,
} from "../api";

import { siteName, t, type Translation } from "../locale";

type Draft = Omit<ManualListingInput, "pricePln" | "areaM2" | "rooms" | "floor" | "market"> & {
  pricePln: number | "";
  areaM2: number | "";
  rooms: number | "";
  floor: number | "";
  market: Exclude<ManualListingInput["market"], null> | "";
};

const accountId = computed(() => me.value && !me.value.isGuest ? me.value.id : null);
const items = ref<OwnListing[] | null>(null);
const editor = ref<{ id: number | null; fields: Draft } | null>(null);
const pendingDelete = ref<OwnListing | null>(null);
const titleInput = ref<HTMLInputElement | null>(null);
const busy = ref(false);
const error = ref<Translation | null>(null);
const feedback = ref<Translation | null>(null);
const reload = ref(0);

watchEffect(() => { document.title = `${t("Moje oferty", "My listings")} · ${siteName.value}`; });

watch([accountId, reload], async ([id], _previous, onCleanup) => {
  const controller = new AbortController();
  onCleanup(() => controller.abort());
  items.value = null;
  editor.value = null;
  pendingDelete.value = null;
  busy.value = false;
  error.value = null;
  feedback.value = null;
  if (id === null) return;
  try {
    items.value = await getOwnListings(controller.signal);
  } catch {
    if (!controller.signal.aborted) error.value = ["Nie udało się pobrać Twoich ofert.", "Could not load your listings."];
  }
}, { immediate: true });

async function openEditor(id: number | null, fields: Draft) {
  feedback.value = null;
  error.value = null;
  pendingDelete.value = null;
  editor.value = { id, fields };
  await nextTick();
  titleInput.value?.focus();
}

function create() {
  void openEditor(null, {
    title: "", authorName: "", city: "Kraków", district: "", description: "",
    pricePln: "", areaM2: "", rooms: "", floor: "", market: "",
  });
}

async function edit(id: number) {
  const account = accountId.value;
  busy.value = true;
  error.value = null;
  feedback.value = null;
  try {
    const item = await getListing(String(id));
    if (accountId.value !== account) return;
    await openEditor(id, {
      title: item.title, authorName: item.authorName ?? "", city: item.city ?? "", district: item.district ?? "",
      description: item.description ?? "", pricePln: item.pricePln ?? "", areaM2: item.areaM2 ?? "",
      rooms: item.rooms ?? "", floor: item.floor ?? "", market: item.market ?? "",
    });
  } catch {
    if (accountId.value === account) error.value = ["Nie udało się otworzyć oferty do edycji.", "Could not open the listing for editing."];
  } finally {
    if (accountId.value === account) busy.value = false;
  }
}

async function save() {
  if (!editor.value || busy.value) return;
  const account = accountId.value;
  const { id, fields } = editor.value;
  const body: ManualListingInput = {
    ...fields,
    pricePln: Number(fields.pricePln),
    areaM2: Number(fields.areaM2),
    rooms: fields.rooms === "" ? null : Number(fields.rooms),
    floor: fields.floor === "" ? null : Number(fields.floor),
    market: fields.market || null,
  };
  busy.value = true;
  error.value = null;
  try {
    let saved: OwnListing;
    if (id === null) {
      const published = await publishListing(body);
      saved = { id: published.id, title: fields.title.trim() };
    } else {
      await updateOwnListing(id, body);
      saved = { id, title: fields.title.trim() };
    }
    if (accountId.value !== account || !items.value) return;
    items.value = id === null ? [saved, ...items.value] : items.value.map((item) => item.id === id ? saved : item);
    feedback.value = id === null ? ["Oferta została opublikowana.", "Listing published."] : ["Zmiany zostały zapisane.", "Changes saved."];
    editor.value = null;
  } catch (e) {
    if (accountId.value === account) {
      error.value = e instanceof ApiError && e.status === 400
        ? ["Sprawdź podane dane. Nazwa autora nie może zawierać adresu e-mail.", "Check the information you entered. The author name cannot contain an email address."]
        : ["Nie udało się zapisać oferty. Spróbuj ponownie.", "Could not save the listing. Please try again."];
    }
  } finally {
    if (accountId.value === account) busy.value = false;
  }
}

async function remove() {
  if (!pendingDelete.value || busy.value) return;
  const account = accountId.value;
  const { id } = pendingDelete.value;
  busy.value = true;
  error.value = null;
  feedback.value = null;
  try {
    await deleteOwnListing(id);
    if (accountId.value !== account || !items.value) return;
    items.value = items.value.filter((item) => item.id !== id);
    favoriteIds.value.delete(id);
    pendingDelete.value = null;
    feedback.value = ["Oferta została usunięta.", "Listing removed."];
  } catch {
    if (accountId.value === account) error.value = ["Nie udało się usunąć oferty. Spróbuj ponownie.", "Could not remove the listing. Please try again."];
  } finally {
    if (accountId.value === account) busy.value = false;
  }
}
</script>

<template>
  <section class="own-listings" aria-labelledby="my-listings-title">
    <div class="heading">
      <h1 id="my-listings-title">{{ t("Moje oferty", "My listings") }}</h1>
      <button v-if="items && !editor" type="button" class="primary" :disabled="busy" @click="create">{{ t("Dodaj ofertę", "Add listing") }}</button>
    </div>

    <p v-if="!me && !notice" class="state" role="status">{{ t("Ładowanie…", "Loading…") }}</p>
    <p v-else-if="!me" class="state error" role="alert">
      {{ t("Nie udało się otworzyć konta.", "Could not open your account.") }} <button type="button" class="ghost" @click="start">{{ t("Spróbuj ponownie", "Try again") }}</button>
    </p>
    <p v-else-if="me.isGuest" class="state">{{ t("Zaloguj się lub załóż konto, aby publikować oferty.", "Sign in or create an account to publish listings.") }}</p>
    <template v-else>
      <p v-if="error" class="state error" role="alert">
        {{ t(...error) }}
        <button v-if="!items" type="button" class="ghost" @click="reload++">{{ t("Spróbuj ponownie", "Try again") }}</button>
      </p>
      <p v-if="feedback" class="feedback" role="status">{{ t(...feedback) }}</p>
      <p v-if="!items && !error" class="state" role="status">{{ t("Ładowanie ofert…", "Loading listings…") }}</p>

      <form v-if="editor" class="editor" @submit.prevent="save">
        <h2>{{ editor.id === null ? t("Nowa oferta", "New listing") : t("Edytuj ofertę", "Edit listing") }}</h2>
        <fieldset :disabled="busy">
          <label>{{ t("Tytuł", "Title") }} <input ref="titleInput" v-model.trim="editor.fields.title" required maxlength="255" /></label>
          <label>
            {{ t("Nazwa autora", "Author name") }}
            <input v-model.trim="editor.fields.authorName" required maxlength="60" pattern="[^@]+" aria-describedby="author-help" />
          </label>
          <p id="author-help" class="hint">{{ t("Ta nazwa będzie widoczna przy ofercie. Podaj nazwę bez adresu e-mail.", "This name appears on your listing. Enter a name without an email address.") }}</p>
          <div class="form-row">
            <label>{{ t("Miasto", "City") }} <input v-model.trim="editor.fields.city" required maxlength="100" /></label>
            <label>{{ t("Dzielnica", "District") }} <input v-model.trim="editor.fields.district" maxlength="100" /></label>
          </div>
          <div class="form-row">
            <label>{{ t("Cena (zł)", "Price (PLN)") }} <input v-model.number="editor.fields.pricePln" type="number" min="0.01" max="99999999.99" step="0.01" required /></label>
            <label>{{ t("Powierzchnia (m²)", "Floor area (m²)") }} <input v-model.number="editor.fields.areaM2" type="number" min="1" max="9999.99" step="0.01" required /></label>
          </div>
          <div class="form-row">
            <label>{{ t("Pokoje", "Rooms") }} <input v-model.number="editor.fields.rooms" type="number" min="1" max="255" /></label>
            <label>{{ t("Piętro", "Floor") }} <input v-model.number="editor.fields.floor" type="number" min="0" max="255" /></label>
          </div>
          <label>{{ t("Rynek", "Market") }}
            <select v-model="editor.fields.market">
              <option value="">{{ t("Brak informacji", "Unknown") }}</option>
              <option value="primary">{{ t("Pierwotny", "New build") }}</option>
              <option value="secondary">{{ t("Wtórny", "Resale") }}</option>
            </select>
          </label>
          <label>{{ t("Opis", "Description") }} <textarea v-model.trim="editor.fields.description" maxlength="6000" rows="5"></textarea></label>
          <div class="actions">
            <button type="submit" class="primary">{{ busy ? t("Zapisywanie…", "Saving…") : editor.id === null ? t("Opublikuj", "Publish") : t("Zapisz zmiany", "Save changes") }}</button>
            <button type="button" class="ghost" @click="editor = null; error = null">{{ t("Anuluj", "Cancel") }}</button>
          </div>
        </fieldset>
      </form>
      <template v-else-if="items">
        <p v-if="!items.length" class="state">{{ t("Nie masz jeszcze własnych ofert.", "You have no listings yet.") }}</p>
        <ul v-else class="owned">
          <li v-for="item in items" :key="item.id">
            <RouterLink :to="{ name: 'detail', params: { id: item.id } }">{{ item.title }}</RouterLink>
            <div class="actions">
              <button type="button" class="ghost" :disabled="busy" :aria-label="t('Edytuj ofertę: ', 'Edit listing: ') + item.title" @click="edit(item.id)">{{ t("Edytuj", "Edit") }}</button>
              <button type="button" class="ghost" :disabled="busy" :aria-label="t('Usuń ofertę: ', 'Remove listing: ') + item.title" @click="pendingDelete = item; error = null; feedback = null">{{ t("Usuń", "Remove") }}</button>
            </div>
            <div v-if="pendingDelete?.id === item.id" class="confirm">
              <p>{{ t("Usunąć tę ofertę? Zniknie z listy wyników i ulubionych.", "Remove this listing? It will disappear from search results and favorites.") }}</p>
              <div class="actions">
                <button type="button" class="ghost" :disabled="busy" @click="pendingDelete = null; error = null">{{ t("Anuluj", "Cancel") }}</button>
                <button type="button" class="danger" :disabled="busy" @click="remove">{{ t("Potwierdź usunięcie", "Confirm removal") }}</button>
              </div>
            </div>
          </li>
        </ul>
      </template>
    </template>
  </section>
</template>

<style scoped>
.own-listings { max-width: 720px; margin: 0 auto; }
.heading { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; margin-bottom: 16px; }
.heading h1 { font-size: 1.6rem; }
.editor, .owned { margin: 0; padding: 16px; border: 1px solid var(--line); border-radius: 8px; background: var(--panel); }
.editor h2 { margin-bottom: 14px; }
.editor fieldset { min-width: 0; gap: 12px; }
.editor label { display: grid; gap: 4px; color: var(--muted); font-size: 0.9rem; }
.editor .hint { margin: -8px 0 0; }
.editor textarea { width: 100%; padding: 9px 10px; resize: vertical; font: inherit; color: var(--ink); background: var(--panel); border: 1px solid var(--line); border-radius: 6px; }
.form-row { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
.actions { flex-wrap: wrap; }
.owned { list-style: none; }
.owned li { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px; overflow-wrap: anywhere; }
.owned li + li { border-top: 1px solid var(--line); margin-top: 12px; padding-top: 12px; }
.owned a { font-weight: 600; }
.feedback, .confirm { padding: 10px 12px; background: #e6ecea; border-radius: 6px; }
.confirm { width: 100%; }
.confirm p { margin: 0 0 8px; }
.danger { background: #7d2a1d; color: #fff; }

@media (max-width: 420px) {
  .form-row { grid-template-columns: minmax(0, 1fr); }
}
</style>
