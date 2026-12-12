const PROFILE_NAME_KEY = "sistema_agentes.profile_name";
const DEFAULT_PROFILE_NAME = "Usuario Local";

export function getProfileName(): string {
  try {
    const value = localStorage.getItem(PROFILE_NAME_KEY)?.trim();
    if (value) return value;
  } catch {
    /* almacenamiento no disponible */
  }
  return DEFAULT_PROFILE_NAME;
}

export function saveProfileName(name: string): void {
  const clean = name.trim() || DEFAULT_PROFILE_NAME;
  try {
    localStorage.setItem(PROFILE_NAME_KEY, clean);
  } catch {
    /* almacenamiento no disponible */
  }
  window.dispatchEvent(new CustomEvent("profile:changed", { detail: clean }));
}
