import { useEffect, useState } from "react";
import { api } from "./api";
import type { LlmProfile } from "./types";

/** Perfiles LLM configurados (fast/reasoning/code), recargados al guardar. */
export function useLlmProfiles() {
  const [profiles, setProfiles] = useState<Record<string, LlmProfile>>({});

  useEffect(() => {
    let alive = true;

    const load = () => {
      api
        .llmConfig()
        .then((config) => {
          if (alive) setProfiles(config.profiles);
        })
        .catch(() => {
          /* la UI funciona con defaults si /llm/config no responde */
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

  return profiles;
}
