import React, { useEffect, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { Check, FileImage, Info, RefreshCw } from 'lucide-react';
import { useLanguage } from '../context/LanguageContext';
import { useTheme } from '../context/ThemeContext';
import {
  ApiError,
  createImageScan,
  pollImageScan,
  submitScanOnce,
  type ImageScanResponse,
  type ScanStatus,
} from '@/services/api';
import { SystemStorage, type ScanRecord } from '@/services/storage';

/**
 * Uploads the original file untouched and follows the scan's real status.
 * The steps below move with the backend, not with a timer.
 */
export const ImageProcessing: React.FC = () => {
  const { lang } = useLanguage();
  const isBn = lang === 'bn';
  const { theme } = useTheme();
  const isLight = theme === 'light';
  const navigate = useNavigate();
  const location = useLocation();
  const navState = location.state as { previewUrl?: string | null; rawFile?: File | null } | undefined;
  const file = navState?.rawFile ?? null;
  const previewUrl = navState?.previewUrl ?? null;

  const [scanId, setScanId] = useState<string | null>(null);
  const [status, setStatus] = useState<ScanStatus>('PENDING');
  const [error, setError] = useState<string | null>(null);

  // Opened directly or refreshed: the file is gone, so start again.
  useEffect(() => {
    if (!file) navigate('/app/image', { replace: true });
  }, [file, navigate]);

  useEffect(() => {
    if (!file) return;
    let cancelled = false;

    const record = (result: ImageScanResponse): ScanRecord => ({
      id: result.scan_id,
      type: 'IMAGE',
      title: result.analysis?.file_name ?? file.name,
      inputText: result.analysis?.file_name ?? file.name,
      result: (result.assessment ?? 'UNABLE_TO_ANALYZE') as ScanRecord['result'],
      confidence: result.confidence ?? 0,
      confidenceDisplay: result.confidence_display ?? '--',
      createdAt: result.created_at || new Date().toISOString(),
      summary: result.summary ?? '',
      summaryBn: result.summary_bn ?? '',
      evidenceCount: result.explanation?.findings?.length ?? 0,
      lifecycleStatus: result.status,
      isDegraded: result.is_degraded,
      details: {
        degradedReason: result.degraded_reason,
        analysis: result.analysis,
        modelRuns: result.model_runs,
        score: result.score,
      },
    });

    (async () => {
      try {
        const accepted = await submitScanOnce(`image:${location.key}`, () => createImageScan(file));
        if (cancelled) return;
        setScanId(accepted.scan_id);
        setStatus(accepted.status);

        const result = await pollImageScan(accepted.scan_id, {
          onUpdate: (s) => {
            if (!cancelled) setStatus(s);
          },
        });
        if (cancelled) return;
        setStatus(result.status);
        SystemStorage.saveScan(record(result));
        navigate(`/app/result/deepfake/${result.scan_id}`, {
          replace: true,
          state: { previewUrl, imageResult: result },
        });
      } catch (e) {
        if (cancelled) return;
        setError(
          e instanceof ApiError
            ? e.detail
            : 'FactLens could not reach the Image Check service. Check that the backend is running.',
        );
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [file, location.key, navigate, previewUrl]);

  if (!file) return null;

  const stage = scanId === null ? 0 : status === 'PENDING' ? 1 : status === 'PROCESSING' ? 2 : 3;
  const steps = [
    isBn ? 'ছবি আপলোড' : 'Uploading the image',
    isBn ? 'সারিতে অপেক্ষমাণ' : 'Waiting in the queue',
    isBn ? 'ImageAuth এবং ফাইল যাচাই চলছে' : 'Running ImageAuth and the file checks',
    isBn ? 'ফলাফল প্রস্তুত' : 'Result ready',
  ];
  const card = isLight ? 'bg-white border-[#C2DCD0]' : 'bg-[#0F1714] border-[#1B2923]';
  const muted = isLight ? 'text-gray-600' : 'text-emerald-200/70';
  const size = file.size >= 1024 * 1024 ? `${(file.size / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(file.size / 1024))} KB`;

  return (
    <div className={`pb-28 max-w-4xl mx-auto px-4 md:px-6 pt-2 md:pt-4 space-y-6 ${isLight ? 'text-gray-900' : 'text-white'}`}>
      <div>
        <h1 className="text-3xl md:text-4xl font-black tracking-tight">
          {isBn ? 'ছবিটি যাচাই করা হচ্ছে' : 'Checking your image'}
        </h1>
        <p className={`mt-2 text-sm font-medium ${muted}`}>
          {isBn
            ? 'সাধারণত ১০-২০ সেকেন্ড লাগে। সার্ভার ব্যস্ত থাকলে বেশি লাগতে পারে।'
            : 'This usually takes 10 to 20 seconds, longer when the server is busy.'}
        </p>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        <div className={`rounded-3xl border p-5 space-y-4 ${card}`}>
          {previewUrl && (
            <img src={previewUrl} alt={file.name} className="w-full max-h-80 object-contain rounded-xl" />
          )}
          <p className="text-xs font-mono flex items-center gap-2 break-all">
            <FileImage className="w-4 h-4 text-blue-500 shrink-0" />
            {file.name} · {size}
          </p>
          {scanId && <p className={`text-[10px] font-mono ${muted}`}>{scanId}</p>}
        </div>

        <div className={`rounded-3xl border p-6 ${card}`}>
          {error ? (
            <div className="space-y-4">
              <p className={`text-sm font-bold flex gap-2 ${isLight ? 'text-red-700' : 'text-red-300'}`}>
                <Info className="w-5 h-5 shrink-0" />
                {error}
              </p>
              <button
                onClick={() => navigate('/app/image')}
                className="px-5 py-3 rounded-xl text-xs font-black bg-blue-600 hover:bg-blue-700 text-white"
              >
                {isBn ? 'আবার চেষ্টা করুন' : 'Try again'}
              </button>
            </div>
          ) : (
            <ol className="space-y-5">
              {steps.map((text, i) => (
                <li key={text} className={`flex items-center gap-3 text-sm font-bold ${i > stage ? 'opacity-40' : ''}`}>
                  <span
                    className={`w-8 h-8 rounded-full flex items-center justify-center shrink-0 text-xs ${
                      i < stage ? 'bg-emerald-600 text-white' : i === stage ? 'bg-blue-600 text-white' : isLight ? 'bg-gray-200' : 'bg-slate-800'
                    }`}
                  >
                    {i < stage ? <Check className="w-4 h-4" /> : i === stage ? <RefreshCw className="w-4 h-4 animate-spin" /> : i + 1}
                  </span>
                  {text}
                </li>
              ))}
            </ol>
          )}
        </div>
      </div>
    </div>
  );
};

export default ImageProcessing;
