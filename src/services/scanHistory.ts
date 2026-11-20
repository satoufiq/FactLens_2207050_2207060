/**
 * Scan history backed by the three services' list endpoints.
 *
 * The backend is the record of what was scanned; browser storage is a cache
 * that keeps the history usable offline and holds the richer per-scan details
 * (evidence, degradation notes) the list endpoints do not return.
 *
 * Backend history is only fetched for a signed-in user: an anonymous list
 * request returns every unassigned scan, which would show one visitor's
 * scans to another.
 */

import {
  deleteImageScan,
  deleteRumorScan,
  deleteScamScan,
  isSignedIn,
  listImageScansApi,
  listScamScansApi,
  listScansApi,
  type BackendScanListItem,
  type ImageScanListItem,
  type ScamScanListItem,
} from './api';
import {
  SystemStorage,
  type ScanLifecycleStatus,
  type ScanRecord,
  type ScanType,
  type ScanVerdict,
} from './storage';

export type HistorySource = 'backend' | 'local';

export interface HistorySnapshot {
  scans: ScanRecord[];
  /** 'backend' when at least one service answered; otherwise the local cache. */
  source: HistorySource;
  /** Services that could not be reached (their entries come from the cache). */
  unreachable: ScanType[];
}

/** The page that shows a scan's result. */
export function resultRoute(type: ScanType, id: string): string {
  const page = type === 'RUMOR' ? 'rumor' : type === 'SCAM' ? 'scam' : 'deepfake';
  return `/app/result/${page}/${id}`;
}

/** FastAPI returns naive UTC timestamps; make them unambiguous. */
function utc(timestamp: string): string {
  return /[zZ]|[+-]\d\d:?\d\d$/.test(timestamp) ? timestamp : `${timestamp}Z`;
}

function percent(confidence?: number | null): string {
  return confidence == null ? '—' : `${(confidence * 100).toFixed(1)}%`;
}

function shorten(text: string, max = 50): string {
  return text.length > max ? `${text.slice(0, max - 3)}...` : text;
}

function fromRumor(item: BackendScanListItem): ScanRecord {
  const claim = item.claim_text ?? '';
  return {
    id: item.scan_id,
    type: 'RUMOR',
    title: shorten(claim) || 'Rumor scan',
    inputText: claim,
    result: (item.verdict ?? 'UNABLE_TO_ANALYZE') as ScanVerdict,
    confidence: item.confidence ?? 0,
    confidenceDisplay: item.confidence_display ?? percent(item.confidence),
    createdAt: utc(item.created_at),
    summary: '',
    evidenceCount: item.evidence_count,
    lifecycleStatus: item.status as ScanLifecycleStatus,
    isDegraded: item.status === 'PARTIAL',
  };
}

function fromScam(item: ScamScanListItem): ScanRecord {
  const preview = item.message_preview ?? '';
  return {
    id: item.scan_id,
    type: 'SCAM',
    title: shorten(preview) || 'Scam check',
    inputText: preview,
    result: (item.risk_level ?? 'UNABLE_TO_ANALYZE') as ScanVerdict,
    confidence: item.confidence ?? 0,
    confidenceDisplay: percent(item.confidence),
    createdAt: utc(item.created_at),
    summary: item.risk_label ?? '',
    evidenceCount: item.indicator_count,
    lifecycleStatus: item.status as ScanLifecycleStatus,
    isDegraded: item.status === 'PARTIAL',
  };
}

function fromImage(item: ImageScanListItem): ScanRecord {
  const name = item.file_name ?? 'Image';
  return {
    id: item.scan_id,
    type: 'IMAGE',
    title: shorten(name),
    inputText: name,
    result: (item.assessment ?? 'UNABLE_TO_ANALYZE') as ScanVerdict,
    confidence: item.confidence ?? 0,
    confidenceDisplay: percent(item.confidence),
    createdAt: utc(item.created_at),
    summary: '',
    lifecycleStatus: item.status as ScanLifecycleStatus,
    isDegraded: item.status === 'PARTIAL',
  };
}

/**
 * Backend fields win; the cached record fills what the list endpoint does not
 * carry (summary, Bangla summary, evidence details).
 */
function mergeRecord(remote: ScanRecord, cached: ScanRecord | undefined): ScanRecord {
  if (!cached) return remote;
  return {
    ...cached,
    ...remote,
    title: cached.title || remote.title,
    summary: cached.summary || remote.summary,
    summaryBn: cached.summaryBn ?? remote.summaryBn,
    inputUrl: cached.inputUrl ?? remote.inputUrl,
    details: cached.details ?? remote.details,
    userId: cached.userId,
  };
}

function newestFirst(a: ScanRecord, b: ScanRecord): number {
  return new Date(b.createdAt).getTime() - new Date(a.createdAt).getTime();
}

/** The cached history, immediately, without touching the network. */
export function cachedHistory(): ScanRecord[] {
  return SystemStorage.getScans().slice().sort(newestFirst);
}

/**
 * Fetch the signed-in user's history from all three services and refresh the
 * cache. Local-only records (scans made before signing in, or while a service
 * was down) are kept, so nothing disappears from the list unexpectedly.
 */
export async function syncScanHistory(): Promise<HistorySnapshot> {
  const local = SystemStorage.getScans();
  if (!isSignedIn()) {
    return { scans: local.slice().sort(newestFirst), source: 'local', unreachable: [] };
  }

  const [rumour, scam, image] = await Promise.all([
    listScansApi(),
    listScamScansApi(),
    listImageScansApi(),
  ]);

  const unreachable: ScanType[] = [];
  if (rumour === null) unreachable.push('RUMOR');
  if (scam === null) unreachable.push('SCAM');
  if (image === null) unreachable.push('IMAGE');
  if (unreachable.length === 3) {
    return { scans: local.slice().sort(newestFirst), source: 'local', unreachable };
  }

  const remote: ScanRecord[] = [
    ...(rumour ?? []).map(fromRumor),
    ...(scam ?? []).map(fromScam),
    ...(image ?? []).map(fromImage),
  ];
  const cachedById = new Map(local.map((record) => [record.id, record]));
  const remoteIds = new Set(remote.map((record) => record.id));

  const merged = [
    ...remote.map((record) => mergeRecord(record, cachedById.get(record.id))),
    ...local.filter((record) => !remoteIds.has(record.id)),
  ].sort(newestFirst);

  SystemStorage.replaceScans(merged);
  return { scans: merged, source: 'backend', unreachable };
}

/**
 * Delete a scan on its service (row and stored files) and from the cache.
 * Returns false when the service could not confirm the deletion; the cached
 * copy is removed either way.
 */
export async function deleteScanEverywhere(id: string, type: ScanType): Promise<boolean> {
  let deleted = true;
  if (isSignedIn()) {
    const remove = type === 'RUMOR' ? deleteRumorScan : type === 'SCAM' ? deleteScamScan : deleteImageScan;
    deleted = await remove(id);
  }
  SystemStorage.deleteScan(id);
  return deleted;
}
