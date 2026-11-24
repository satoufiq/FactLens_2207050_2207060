/** Unit tests, component: frontend (10). */
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { LanguageProvider } from '../context/LanguageContext';
import { ThemeProvider } from '../context/ThemeContext';
import { MODELS } from '../data/models';
import DeepfakeResult from '../pages/DeepfakeResult';
import { ApiError, errorDetailText, listScansApi } from '../services/api';
import { imageLabel } from '../services/imageLabels';
import { removeEvidence, saveEvidence } from '../services/savedEvidence';
import { deleteScanEverywhere, resultRoute, syncScanHistory } from '../services/scanHistory';
import { SystemStorage, type SavedEvidenceItem, type ScanRecord } from '../services/storage';

const json = (body: unknown, status = 200) =>
  new Response(status === 204 ? null : JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });

const record = (id: string, extra: Partial<ScanRecord> = {}): ScanRecord => ({
  id, type: 'SCAM', title: id, inputText: id, result: 'LOW_RISK', confidence: 0.9, confidenceDisplay: '90%',
  createdAt: '2026-11-20T10:00:00Z', summary: '', ...extra,
});

const evidence = (id: string): SavedEvidenceItem => ({
  id, scanId: 'FL-1', title: 't', sourceName: 's', sourceType: 'x', url: '/app/result/scam/FL-1', relevanceScore: 50,
  relationship: 'NEUTRAL', snippet: '', savedAt: '2026-11-20T10:00:00Z', collection: '',
});

const signIn = () => localStorage.setItem('factlens_access_token', 'token');

const imageResult = (over: Record<string, unknown>) => ({
  scan_id: 'FL-IMG', type: 'IMAGE', status: 'COMPLETED', is_terminal: true, is_degraded: false, assessment: 'NO_AI_SIGNS',
  band: 'Likely real', p_ai: 0.08, warnings: [], model_version: 'imageauth-x', summary: 'summary text', model_runs: [],
  analysis: { id: 1, file_name: 'photo.jpg', file_retained: true, image_metadata: {} }, created_at: '2026-11-20T10:00:00Z',
  explanation: { headline: 'x', headline_bn: 'x', summary: '', findings: [], standing_caveat: 'not proof', standing_caveat_bn: '' },
  ...over,
});

const showImage = (result: unknown, path = '/app/result/deepfake/FL-IMG') =>
  render(
    <LanguageProvider>
      <ThemeProvider>
        <MemoryRouter initialEntries={[{ pathname: path, state: result ? { imageResult: result } : undefined }]}>
          <Routes>
            <Route path="/app/result/deepfake/:id?" element={<DeepfakeResult />} />
          </Routes>
        </MemoryRouter>
      </ThemeProvider>
    </LanguageProvider>,
  );

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  localStorage.setItem('factlens_lang', 'en');
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe('labels and facts', () => {
  it('never calls an image real or authentic', () => {
    for (const code of ['LIKELY_AI_GENERATED', 'UNCERTAIN', 'NO_AI_SIGNS', 'LIKELY_AUTHENTIC', 'UNABLE_TO_ANALYZE', 'anything', null]) {
      const label = imageLabel(code);
      expect(`${label.en} ${label.shortEn}`).not.toMatch(/authentic|\breal\b|genuine/i);
      expect(label.bn).toBeTruthy();
    }
  });

  it('describes exactly the three models', () => {
    expect(MODELS.map((m) => m.name)).toEqual(['BanglaVerify v2', 'ScamNet-BN', 'ImageAuth']);
    for (const m of MODELS) expect(m.weakness && m.evaluation && m.decidesBn).toBeTruthy();
  });

  it('opens each scan type on its own result page', () => {
    expect([resultRoute('RUMOR', '1'), resultRoute('SCAM', '2'), resultRoute('IMAGE', '3')]).toEqual([
      '/app/result/rumor/1', '/app/result/scam/2', '/app/result/deepfake/3',
    ]);
  });
});

describe('api', () => {
  it('flattens validation errors into readable text', () => {
    expect(errorDetailText([{ loc: ['body', 'claim'], msg: 'Value error, too short' }])).toBe('claim: too short');
    expect(errorDetailText('plain')).toBe('plain');
    expect(new ApiError(400, 'bad').detail).toBe('bad');
  });

  it('tells an unreachable service from an empty list', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => { throw new TypeError('offline'); }));
    expect(await listScansApi()).toBeNull();
    vi.stubGlobal('fetch', vi.fn(async () => json([])));
    expect(await listScansApi()).toEqual([]);
  });
});

describe('history and saved items', () => {
  it('does not ask the server for history when signed out', async () => {
    const fetch = vi.fn();
    vi.stubGlobal('fetch', fetch);
    SystemStorage.saveScan(record('a'));
    expect((await syncScanHistory()).source).toBe('local');
    expect(fetch).not.toHaveBeenCalled();
  });

  it('lets the server verdict win and keeps cached details', async () => {
    signIn();
    SystemStorage.saveScan(record('FL-9', { result: 'LOW_RISK', summary: 'kept', details: { a: 1 } }));
    vi.stubGlobal('fetch', vi.fn(async (url: string) =>
      json(url.includes('/scams/') ? [{ scan_id: 'FL-9', status: 'COMPLETED', risk_level: 'HIGH_RISK', indicator_count: 0, created_at: '2026-11-21T00:00:00' }] : [])));
    const [scan] = (await syncScanHistory()).scans;
    expect([scan.result, scan.summary, scan.details]).toEqual(['HIGH_RISK', 'kept', { a: 1 }]);
    expect(scan.createdAt.endsWith('Z')).toBe(true);
  });

  it('reports a deletion the server did not confirm', async () => {
    signIn();
    SystemStorage.saveScan(record('FL-9'));
    vi.stubGlobal('fetch', vi.fn(async () => json({ detail: 'no' }, 403)));
    expect(await deleteScanEverywhere('FL-9', 'SCAM')).toBe(false);
    expect(SystemStorage.getScanById('FL-9')).toBeNull();
  });

  it('sends saved items to the server with an absolute link and removes them', async () => {
    signIn();
    const calls: [string, RequestInit][] = [];
    vi.stubGlobal('fetch', vi.fn(async (url: string, init: RequestInit) => {
      calls.push([url, init]);
      return init.method === 'DELETE' ? json(null, 204) : json({ id: '1', created_at: '2026-11-21T00:00:00' }, 201);
    }));
    expect(await saveEvidence(evidence('ev-1'))).toBe(true);
    expect(JSON.parse(String(calls[0][1].body)).url).toMatch(/^https?:\/\/.+\/app\/result\/scam\/FL-1$/);
    expect(await removeEvidence('ev-1')).toBe(true);
    expect(SystemStorage.getSavedEvidence()).toEqual([]);
  });
});

describe('image result page', () => {
  it('shows only what the backend returned, and nothing without a result', async () => {
    showImage(imageResult({}));
    expect(screen.getByText('No signs of AI generation found')).toBeTruthy();
    expect(screen.getByText('8%')).toBeTruthy();
    cleanup();

    showImage(imageResult({ assessment: 'UNABLE_TO_ANALYZE', band: null, p_ai: null, is_degraded: true, degraded_reason: [{ component: 'ImageAuth', reason: 'x', user_message: 'detector is not running', severity: 'PARTIAL' }] }));
    expect(screen.getByText('detector is not running')).toBeTruthy();
    expect(screen.queryByText('AI likelihood')).toBeNull();
    cleanup();

    vi.stubGlobal('fetch', vi.fn(async () => json({ detail: "Scan 'FL-IMG' not found." }, 404)));
    showImage(null);
    await waitFor(() => expect(screen.getByText("Scan 'FL-IMG' not found.")).toBeTruthy());
  });
});
