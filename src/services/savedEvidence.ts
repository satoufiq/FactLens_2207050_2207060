/**
 * Saved evidence, stored per user on the identity service.
 *
 * Browser storage is a write-through cache: saving shows at once, and works
 * offline or signed out. For a signed-in user every change is sent to the
 * server, and `syncSavedEvidence` reconciles the two:
 *
 *   * on the server                      -> shown (server copy wins)
 *   * cached, never confirmed (no syncedAt) -> uploaded now
 *   * cached, confirmed before, now gone  -> deleted elsewhere; dropped here
 */

import {
  createCollectionApi,
  deleteSavedEvidenceApi,
  isSignedIn,
  listCollectionsApi,
  listSavedEvidenceApi,
  moveSavedEvidenceApi,
  saveEvidenceApi,
  type SavedEvidenceDto,
  type SavedEvidencePayload,
} from './api';
import { SystemStorage, type SavedEvidenceItem } from './storage';

export interface SavedEvidenceSnapshot {
  items: SavedEvidenceItem[];
  /** Collection names, with how many items each holds. */
  collections: { name: string; count: number }[];
  source: 'backend' | 'local';
}

function absoluteHttpUrl(url: string | undefined): string | null {
  if (!url) return null;
  if (/^https?:\/\//i.test(url)) return url;
  // In-app links (e.g. /app/result/scam/<id>) are stored as absolute URLs.
  if (url.startsWith('/') && typeof window !== 'undefined') return `${window.location.origin}${url}`;
  return null;
}

function toPayload(item: SavedEvidenceItem): SavedEvidencePayload {
  return {
    client_key: item.id,
    scan_id: item.scanId || null,
    item_type: item.itemType ?? 'CLAIM_EVIDENCE',
    title: item.title || 'Saved item',
    title_bn: item.titleBn ?? null,
    description: item.snippet || null,
    description_bn: item.snippetBn ?? null,
    relationship: item.relationship ?? null,
    source_name: item.sourceName || null,
    source_type: item.sourceType || null,
    url: absoluteHttpUrl(item.url),
    confidence: Number.isFinite(item.relevanceScore) ? Math.max(0, Math.min(100, item.relevanceScore)) : null,
    collection: item.collection || null,
  };
}

function fromDto(dto: SavedEvidenceDto): SavedEvidenceItem {
  return {
    id: dto.client_key,
    scanId: dto.scan_id ?? '',
    itemType: dto.item_type,
    title: dto.title,
    titleBn: dto.title_bn ?? undefined,
    sourceName: dto.source_name ?? '',
    sourceType: dto.source_type ?? '',
    url: dto.url ?? '',
    relevanceScore: dto.confidence ?? 0,
    relationship: (dto.relationship ?? 'NEUTRAL') as SavedEvidenceItem['relationship'],
    snippet: dto.description ?? '',
    snippetBn: dto.description_bn ?? undefined,
    savedAt: /[zZ]|[+-]\d\d:?\d\d$/.test(dto.created_at) ? dto.created_at : `${dto.created_at}Z`,
    collection: dto.collection ?? '',
    syncedAt: new Date().toISOString(),
  };
}

function countCollections(items: SavedEvidenceItem[], names: string[]) {
  const all = Array.from(new Set([...names, ...items.map((i) => i.collection).filter(Boolean)]));
  return all.map((name) => ({ name, count: items.filter((i) => i.collection === name).length }));
}

/** Save an item. Returns false only when a signed-in save did not reach the server. */
export async function saveEvidence(item: SavedEvidenceItem): Promise<boolean> {
  SystemStorage.saveEvidence(item);
  if (item.collection) SystemStorage.addCollection(item.collection);
  if (!isSignedIn()) return true;
  const saved = await saveEvidenceApi(toPayload(item));
  if (saved) SystemStorage.updateSavedEvidence(item.id, { syncedAt: new Date().toISOString() });
  return saved !== null;
}

export async function removeEvidence(id: string): Promise<boolean> {
  SystemStorage.removeSavedEvidence(id);
  if (!isSignedIn()) return true;
  return deleteSavedEvidenceApi(id);
}

export async function moveEvidence(id: string, collection: string): Promise<boolean> {
  SystemStorage.updateSavedEvidence(id, { collection });
  SystemStorage.addCollection(collection);
  if (!isSignedIn()) return true;
  return moveSavedEvidenceApi(id, collection || null);
}

export async function createCollection(name: string): Promise<boolean> {
  SystemStorage.addCollection(name);
  if (!isSignedIn()) return true;
  return (await createCollectionApi(name)) !== null;
}

export function cachedSavedEvidence(): SavedEvidenceSnapshot {
  const items = SystemStorage.getSavedEvidence();
  return { items, collections: countCollections(items, SystemStorage.getCollections()), source: 'local' };
}

export async function syncSavedEvidence(): Promise<SavedEvidenceSnapshot> {
  if (!isSignedIn()) return cachedSavedEvidence();

  const [remote, remoteCollections] = await Promise.all([listSavedEvidenceApi(), listCollectionsApi()]);
  if (remote === null) return cachedSavedEvidence();

  const local = SystemStorage.getSavedEvidence();
  const remoteKeys = new Set(remote.map((d) => d.client_key));
  const items = remote.map(fromDto);

  // Saved here but never confirmed by the server: upload now.
  for (const item of local) {
    if (remoteKeys.has(item.id) || item.syncedAt) continue;
    const saved = await saveEvidenceApi(toPayload(item));
    items.push(saved ? fromDto(saved) : item);
  }

  items.sort((a, b) => new Date(b.savedAt).getTime() - new Date(a.savedAt).getTime());
  const names = (remoteCollections ?? []).map((c) => c.name);
  SystemStorage.replaceSavedEvidence(items);
  SystemStorage.replaceCollections(Array.from(new Set([...names, ...SystemStorage.getCollections()])));

  return {
    items,
    collections: countCollections(items, SystemStorage.getCollections()),
    source: 'backend',
  };
}
