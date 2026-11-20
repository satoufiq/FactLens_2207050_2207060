import { useCallback, useEffect, useState } from 'react';
import type { ScanRecord, ScanType } from '@/services/storage';
import {
  cachedHistory,
  deleteScanEverywhere,
  syncScanHistory,
  type HistorySource,
} from '@/services/scanHistory';

/**
 * The user's scan history: shown from the cache at once, then refreshed from
 * the backend. `key` should change when the signed-in user changes.
 */
export function useScanHistory(key: unknown) {
  const [scans, setScans] = useState<ScanRecord[]>(cachedHistory);
  const [source, setSource] = useState<HistorySource>('local');
  const [unreachable, setUnreachable] = useState<ScanType[]>([]);
  const [syncing, setSyncing] = useState(false);

  const refresh = useCallback(async () => {
    setSyncing(true);
    try {
      const snapshot = await syncScanHistory();
      setScans(snapshot.scans);
      setSource(snapshot.source);
      setUnreachable(snapshot.unreachable);
    } finally {
      setSyncing(false);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      // A different user means a different cache; show it before the network answers.
      if (!cancelled) setScans(cachedHistory());
      const snapshot = await syncScanHistory();
      if (cancelled) return;
      setScans(snapshot.scans);
      setSource(snapshot.source);
      setUnreachable(snapshot.unreachable);
    })();
    return () => {
      cancelled = true;
    };
  }, [key]);

  const remove = useCallback(async (id: string, type: ScanType) => {
    setScans((prev) => prev.filter((s) => s.id !== id));
    return deleteScanEverywhere(id, type);
  }, []);

  return { scans, source, unreachable, syncing, refresh, remove };
}
