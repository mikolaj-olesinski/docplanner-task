import { computed, ref } from "vue";

type Locale = "pl" | "en";
export type Translation = readonly [polish: string, english: string];

const storageKey = "listings-language";

function storedLocale(): Locale {
  try {
    return localStorage.getItem(storageKey) === "en" ? "en" : "pl";
  } catch {
    return "pl";
  }
}

export const locale = ref<Locale>(storedLocale());
document.documentElement.lang = locale.value;

export function setLocale(value: Locale) {
  locale.value = value;
  document.documentElement.lang = value;
  try {
    localStorage.setItem(storageKey, value);
  } catch {
    // The current page can still use the chosen language.
  }
}

export const t = (polish: string, english: string) => locale.value === "en" ? english : polish;
export const siteName = computed(() => t("Mieszkania Kraków", "Kraków Apartments"));
export const intlLocale = computed(() => t("pl-PL", "en-GB"));

export const formatNumber = (value: number, options?: Intl.NumberFormatOptions) =>
  new Intl.NumberFormat(intlLocale.value, options).format(value);
