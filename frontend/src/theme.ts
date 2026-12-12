/** El sistema usa únicamente el tema oscuro de referencia. */
export function initTheme(): void {
  if (typeof document !== "undefined") {
    document.documentElement.dataset.theme = "dark";
  }
}
