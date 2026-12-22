import { useEffect, useState } from 'react';
import { progressApi } from '../../../api/progressApi';
import type { ClubMetricsResponse } from '../../../types/progressTypes';

export interface ClubMetricsState {
  data: ClubMetricsResponse | null;
  loading: boolean;
  error: Error | null;
}

export function useClubMetrics(club?: string): ClubMetricsState {
  const [state, setState] = useState<ClubMetricsState>({
    data: null,
    loading: true,
    error: null,
  });

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      setState((prev) => ({ ...prev, loading: true, error: null }));
      try {
        const data = await progressApi.getClubMetrics(club);
        if (!cancelled) {
          setState({ data, loading: false, error: null });
        }
      } catch (err) {
        if (!cancelled) {
          setState((prev) => ({
            ...prev,
            loading: false,
            error: err instanceof Error ? err : new Error('Unknown error'),
          }));
        }
      }
    };
    load();
    return () => {
      cancelled = true;
    };
  }, [club]);

  return state;
}
