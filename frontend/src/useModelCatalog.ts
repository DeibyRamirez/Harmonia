import { useEffect, useState } from "react";
import { api } from "./api";
import type { ModelCatalog } from "./types";

/** Catálogo de modelos (locales + proveedores) recargado al guardar config. */
export function useModelCatalog() {
  const [catalog, setCatalog] = useState<ModelCatalog | null>(null);

  useEffect(() => {
    let alive = true;

    const load = () => {
      api
        .llmModels()
        .then((data) => {
          if (alive) setCatalog(data);
        })
        .catch(() => {
          /* fallback a los slots si el catálogo falla */
        });
    };

    load();
    const onChanged = () => load();
    window.addEventListener("llm:changed", onChanged);
    return () => {
      alive = false;
      window.removeEventListener("llm:changed", onChanged);
    };
  }, []);

  return catalog;
}
