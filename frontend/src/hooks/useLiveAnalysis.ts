import { useEffect, useState } from "react";
import { ApiError, getAnalysis } from "../services/api";
import type { AnalysisRead } from "../types/api";

const FIRST_DELAY_MS = 400;
const MAX_DELAY_MS = 5000;
const SLOW_AFTER_MS = 15_000;

export function isFinished(analysis: AnalysisRead): boolean {
  return analysis.status === "completed" || analysis.status === "failed";
}

export interface LiveAnalysis {
  analysis: AnalysisRead | undefined;
  /** Lleva esperando más de lo normal. */
  slow: boolean;
}

/**
 * Mantiene al día un análisis ya cargado: mientras no termina, lo consulta con esperas crecientes.
 * Un fallo de red no interrumpe la espera; si el análisis ya no existe, llama a `onGone`.
 */
export function useLiveAnalysis(loaded: AnalysisRead | undefined, onGone: () => void): LiveAnalysis {
  const [latest, setLatest] = useState(loaded);
  const [slow, setSlow] = useState(false);

  useEffect(() => {
    setLatest(loaded);
    setSlow(false);
    if (!loaded || isFinished(loaded)) return;

    const { id } = loaded;
    const startedAt = Date.now();
    let active = true;
    let timer: ReturnType<typeof setTimeout>;

    async function check(delay: number) {
      try {
        const next = await getAnalysis(id);
        if (!active) return;
        setLatest(next);
        if (isFinished(next)) return;
      } catch (error) {
        if (!active) return;
        if (error instanceof ApiError && error.status === 404) return onGone();
      }
      setSlow(Date.now() - startedAt >= SLOW_AFTER_MS);
      schedule(Math.min(delay * 1.5, MAX_DELAY_MS));
    }

    function schedule(delay: number) {
      timer = setTimeout(() => void check(delay), delay);
    }

    schedule(FIRST_DELAY_MS);
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [loaded, onGone]);

  // Al cambiar de análisis, `latest` tarda un render en ponerse al día.
  return { analysis: latest?.id === loaded?.id ? latest : loaded, slow };
}
