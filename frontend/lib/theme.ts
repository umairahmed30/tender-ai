export type Theme = "light" | "dark";

/** The server reads this cookie, so a page never shows the wrong colors first. */
export const THEME_COOKIE = "tender-theme";
const YEAR = 365 * 24 * 60 * 60;

/** The app starts light. Only a person's own choice makes it dark. */
export const readTheme = (value: string | undefined): Theme => (value === "dark" ? "dark" : "light");

/** Change the colors at once and keep the choice in this browser. The server reads it for the next page. */
export function chooseTheme(theme: Theme): void {
  document.documentElement.dataset.theme = theme;
  document.cookie = `${THEME_COOKIE}=${theme}; path=/; max-age=${YEAR}; samesite=lax`;
}
