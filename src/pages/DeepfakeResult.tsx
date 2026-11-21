import React, { useEffect, useState } from 'react';
import { Link, useLocation, useParams } from 'react-router-dom';
import {
  AlertTriangle,
  Bookmark,
  BookmarkCheck,
  HelpCircle,
  Info,
  MinusCircle,
  RotateCcw,
  ScanSearch,
  Sparkles,
} from 'lucide-react';
import { useLanguage } from '../context/LanguageContext';
import { useTheme } from '../context/ThemeContext';
import { ApiError, getImageScan, type ImageScanResponse } from '@/services/api';
import { imageLabel } from '@/services/imageLabels';
import { SystemStorage } from '@/services/storage';
import { removeEvidence, saveEvidence } from '@/services/savedEvidence';

/**
 * The result of one image scan. Everything on this page comes from the
 * backend; without a backend result there is nothing to show.
 */
export const DeepfakeResult: React.FC = () => {
  const { lang } = useLanguage();
  const isBn = lang === 'bn';
  const { theme } = useTheme();
  const isLight = theme === 'light';
  const { id } = useParams<{ id?: string }>();
  const location = useLocation();
  const navState = location.state as
    | { previewUrl?: string | null; imageResult?: ImageScanResponse | null; imageError?: string | null }
    | undefined;

  const passed = navState?.imageResult ?? null;
  const passedResult = passed && (!id || passed.scan_id === id) ? passed : null;
  const [fetched, setFetched] = useState<ImageScanResponse | null>(null);
  const [fetchError, setFetchError] = useState<string | null>(null);
  const [savedOverride, setSavedOverride] = useState<boolean | null>(null);

  useEffect(() => {
    if (passedResult || !id) return;
    let cancelled = false;
    getImageScan(id)
      .then((r) => !cancelled && setFetched(r))
      .catch((e) => {
        if (!cancelled) setFetchError(e instanceof ApiError ? e.detail : 'The Image Check service could not be reached.');
      });
    return () => {
      cancelled = true;
    };
  }, [id, passedResult]);

  const r = passedResult ?? (fetched && fetched.scan_id === id ? fetched : null);
  const error = r ? null : navState?.imageError ?? fetchError;

  const card = isLight ? 'bg-white border-[#C2DCD0]' : 'bg-[#0F1714] border-[#1B2923]';
  const muted = isLight ? 'text-gray-600' : 'text-emerald-200/70';
  const page = `pb-28 max-w-4xl mx-auto px-4 md:px-6 pt-2 md:pt-4 space-y-6 ${isLight ? 'text-gray-900' : 'text-white'}`;
  const checkAnother = (
    <Link
      to="/app/image"
      className="px-6 py-3.5 rounded-xl text-xs font-black bg-blue-600 hover:bg-blue-700 text-white inline-flex items-center justify-center gap-2 shadow-lg"
    >
      <RotateCcw className="w-4 h-4" />
      {isBn ? 'অন্য একটি ছবি পরীক্ষা করুন' : 'Check another image'}
    </Link>
  );

  if (!r) {
    const loading = Boolean(id) && !error;
    return (
      <div className={page}>
        <div className={`rounded-3xl border p-8 space-y-4 ${card}`}>
          <h1 className="text-2xl font-black">
            {loading
              ? isBn ? 'ফলাফল লোড হচ্ছে…' : 'Loading the result…'
              : error
                ? isBn ? 'ছবিটি বিশ্লেষণ করা যায়নি' : 'This image could not be analyzed'
                : isBn ? 'কোনো ফলাফল নেই' : 'There is no result to show'}
          </h1>
          {!loading && (
            <p className={`text-sm font-medium ${muted}`}>
              {error ?? (isBn ? 'প্রথমে একটি ছবি আপলোড করুন।' : 'Upload an image first.')}
            </p>
          )}
          {!loading && checkAnother}
        </div>
      </div>
    );
  }

  const label = imageLabel(r.assessment);
  const ex = r.explanation;
  const pct = r.p_ai == null ? null : Math.round(r.p_ai * 100);
  const summary = isBn ? r.summary_bn || r.summary : r.summary;
  const metadataNote = isBn ? ex?.metadata_note_bn || ex?.metadata_note : ex?.metadata_note;
  const about = isBn ? ex?.about_bn || ex?.about : ex?.about;
  const caveat = isBn ? ex?.standing_caveat_bn || ex?.standing_caveat : ex?.standing_caveat;
  const meta = (r.analysis?.image_metadata ?? {}) as Record<string, unknown>;
  const exif = (meta.exif ?? {}) as Record<string, unknown>;
  const camera = [exif.Make, exif.Model].filter(Boolean).join(' ');
  const none = isBn ? 'নেই' : 'Not present';
  const fileFacts: [string, string][] = [
    [isBn ? 'ফাইল' : 'File', r.analysis?.file_name ?? '—'],
    [isBn ? 'ফরম্যাট' : 'Format', String(meta.format ?? r.analysis?.file_type ?? '—')],
    [isBn ? 'আকার' : 'Dimensions', r.analysis?.width ? `${r.analysis.width} × ${r.analysis.height}` : '—'],
    [isBn ? 'ক্যামেরা (EXIF)' : 'Camera (EXIF)', camera || none],
    [isBn ? 'সফটওয়্যার ট্যাগ' : 'Software tag', meta.software ? String(meta.software) : none],
    [isBn ? 'তোলার সময়' : 'Taken', meta.datetime_original ? String(meta.datetime_original) : none],
    ['C2PA', meta.has_c2pa ? (isBn ? 'আছে (যাচাই করা হয়নি)' : 'Present (not verified)') : none],
  ];

  const evidenceKey = `ev-${r.scan_id}`;
  const isSaved = savedOverride ?? SystemStorage.isEvidenceSaved(evidenceKey);
  const toggleSave = () => {
    if (isSaved) {
      void removeEvidence(evidenceKey);
    } else {
      void saveEvidence({
        id: evidenceKey,
        scanId: r.scan_id,
        itemType: 'IMAGE_SIGNAL',
        title: r.analysis?.file_name ?? 'Image scan',
        sourceName: `Image Check · ${label.en}`,
        sourceType: 'Image scan',
        url: `/app/result/deepfake/${r.scan_id}`,
        relevanceScore: pct ?? 0,
        relationship: r.assessment === 'LIKELY_AI_GENERATED' ? 'DETECTED' : 'INSUFFICIENT',
        snippet: r.summary ?? '',
        snippetBn: r.summary_bn ?? undefined,
        savedAt: new Date().toISOString(),
        collection: '',
      });
    }
    setSavedOverride(!isSaved);
  };

  const tones = {
    purple: { text: isLight ? 'text-purple-800' : 'text-purple-300', border: isLight ? 'border-purple-300' : 'border-purple-500/40', bar: 'bg-purple-600', icon: Sparkles },
    amber: { text: isLight ? 'text-amber-800' : 'text-amber-300', border: isLight ? 'border-amber-300' : 'border-amber-500/40', bar: 'bg-amber-500', icon: HelpCircle },
    blue: { text: isLight ? 'text-blue-800' : 'text-blue-300', border: isLight ? 'border-blue-300' : 'border-blue-500/40', bar: 'bg-blue-600', icon: ScanSearch },
    slate: { text: isLight ? 'text-slate-700' : 'text-slate-300', border: isLight ? 'border-slate-300' : 'border-slate-600', bar: 'bg-slate-500', icon: MinusCircle },
  } as const;
  const tone = tones[label.tone];
  const Icon = tone.icon;
  const amberBox = isLight ? 'bg-amber-50 border-amber-300 text-amber-900' : 'bg-amber-500/10 border-amber-500/40 text-amber-100';

  const pointsTo = (p: string): [string, string] => {
    if (p === 'synthetic')
      return [isBn ? 'এআই/সম্পাদনার ইঙ্গিত' : 'Suggests AI or editing', isLight ? 'bg-amber-100 text-amber-800' : 'bg-amber-500/15 text-amber-300'];
    if (p === 'camera' || p === 'authentic')
      return [isBn ? 'ক্যামেরার সঙ্গে সঙ্গতিপূর্ণ' : 'Consistent with a camera', isLight ? 'bg-emerald-100 text-emerald-800' : 'bg-emerald-500/15 text-emerald-300'];
    return [isBn ? 'নিরপেক্ষ' : 'Neutral', isLight ? 'bg-gray-100 text-gray-700' : 'bg-gray-500/15 text-gray-300'];
  };

  return (
    <div className={page}>
      <div className={`rounded-3xl border shadow-xl overflow-hidden ${card} ${tone.border}`}>
        <div className="grid grid-cols-1 md:grid-cols-12">
          <div className={`${navState?.previewUrl ? 'md:col-span-7' : 'md:col-span-12'} p-7 md:p-9 space-y-5`}>
            <div className="flex items-center gap-4">
              <div className={`w-14 h-14 rounded-2xl flex items-center justify-center text-white shrink-0 ${tone.bar}`}>
                <Icon className="w-7 h-7" />
              </div>
              <div>
                <p className={`text-[11px] font-mono font-black uppercase tracking-widest ${muted}`}>
                  {isBn ? 'ছবি যাচাইয়ের ফলাফল' : 'Image Check result'}
                </p>
                <h1 className={`text-2xl md:text-3xl font-black tracking-tight ${tone.text}`}>{isBn ? label.bn : label.en}</h1>
              </div>
            </div>

            {pct != null && (
              <div>
                <div className="flex justify-between text-xs font-bold mb-1.5">
                  <span className={muted}>{isBn ? 'এআই সম্ভাবনা' : 'AI likelihood'}</span>
                  <span className={tone.text}>{pct}%</span>
                </div>
                <div className={`w-full h-2.5 rounded-full overflow-hidden ${isLight ? 'bg-gray-200' : 'bg-[#1C2B25]'}`}>
                  <div className={`${tone.bar} h-full rounded-full`} style={{ width: `${pct}%` }} />
                </div>
              </div>
            )}

            {summary && <p className="text-sm leading-relaxed font-medium">{summary}</p>}

            {metadataNote && (
              <div className={`rounded-2xl border p-4 flex gap-3 ${amberBox}`}>
                <AlertTriangle className="w-5 h-5 shrink-0" />
                <p className="text-sm font-semibold leading-relaxed">{metadataNote}</p>
              </div>
            )}

            {(ex?.reliability_notes ?? []).map((note) => (
              <p key={note.code} className={`text-xs font-bold flex items-center gap-2 ${isLight ? 'text-amber-800' : 'text-amber-300'}`}>
                <AlertTriangle className="w-4 h-4 shrink-0" />
                {isBn ? note.text_bn : note.text}
              </p>
            ))}

            {r.is_degraded && (
              <div className={`rounded-2xl border p-4 ${amberBox}`}>
                <p className="text-[11px] font-black uppercase tracking-widest">{isBn ? 'আংশিক ফলাফল' : 'Partial result'}</p>
                {(r.degraded_reason ?? []).map((d, i) => (
                  <p key={i} className="mt-1.5 text-sm font-semibold leading-relaxed">
                    {isBn ? d.user_message_bn || d.user_message : d.user_message}
                  </p>
                ))}
              </div>
            )}
          </div>

          {navState?.previewUrl && (
            <div className={`md:col-span-5 p-5 flex items-center justify-center ${isLight ? 'bg-[#F4F9F6]' : 'bg-[#080C0B]/60'}`}>
              <img src={navState.previewUrl} alt={r.analysis?.file_name ?? ''} className="max-h-80 max-w-full rounded-xl object-contain" />
            </div>
          )}
        </div>
      </div>

      {caveat && (
        <div className={`rounded-xl border-l-4 pl-4 py-2 ${isLight ? 'border-blue-400 text-blue-900' : 'border-blue-500 text-blue-200'}`}>
          <p className="text-xs leading-relaxed font-semibold">{caveat}</p>
        </div>
      )}

      <div className={`rounded-3xl border p-6 md:p-7 space-y-4 ${card}`}>
        <div>
          <h2 className="text-lg font-black">{isBn ? 'ফাইলের তথ্য' : 'File checks'}</h2>
          <p className={`text-xs mt-1 ${muted}`}>
            {isBn
              ? 'আলাদা প্রমাণ। ক্যামেরার তথ্য নকল করা যায় এবং বেশিরভাগ সোশ্যাল মিডিয়া তা মুছে দেয়, তাই এটি উপরের ফলাফল বদলায় না।'
              : 'Separate evidence. Camera details can be faked and most social platforms remove them, so these do not change the result above.'}
          </p>
        </div>
        <dl className="grid grid-cols-1 sm:grid-cols-2 gap-x-8 gap-y-2 text-xs font-mono">
          {fileFacts.map(([k, v]) => (
            <div key={k} className={`flex justify-between gap-4 border-b pb-2 ${isLight ? 'border-gray-200' : 'border-[#1B2923]'}`}>
              <dt className={muted}>{k}</dt>
              <dd className="font-bold text-right break-all">{v}</dd>
            </div>
          ))}
        </dl>
        {(ex?.findings ?? []).map((f, i) => {
          const [text, cls] = pointsTo(f.points_to);
          return (
            <div key={`${f.code}-${i}`} className={`rounded-xl border p-3 text-xs ${isLight ? 'border-[#E2ECE7] bg-[#F7FBF9]' : 'border-[#1B2923] bg-[#0A0F0D]'}`}>
              <div className="flex items-center gap-2">
                <span className={`px-2 py-0.5 rounded-full text-[10px] font-black ${cls}`}>{text}</span>
                <span className="font-mono opacity-50">{f.source}</span>
              </div>
              <p className="mt-2 leading-relaxed">{isBn ? f.text_bn || f.text : f.text}</p>
              {f.caveat && <p className="mt-1 italic opacity-60">{f.caveat}</p>}
            </div>
          );
        })}
      </div>

      {about && pct != null && (
        <div className={`rounded-3xl border p-6 flex gap-3 ${card}`}>
          <Info className="w-5 h-5 text-blue-500 shrink-0" />
          <div>
            <h2 className="text-sm font-black">{isBn ? 'এই যাচাই সম্পর্কে' : 'About this check'}</h2>
            <p className={`mt-1 text-xs leading-relaxed ${muted}`}>{about}</p>
          </div>
        </div>
      )}

      <p className={`text-[10px] font-mono ${muted}`}>
        {r.scan_id}
        {r.model_version ? ` · ${r.model_version}` : ''}
      </p>

      <div className="flex flex-col sm:flex-row gap-3 justify-between">
        {checkAnother}
        <button
          onClick={toggleSave}
          className={`px-5 py-3.5 rounded-xl text-xs font-bold border inline-flex items-center justify-center gap-2 ${card}`}
        >
          {isSaved ? <BookmarkCheck className="w-4 h-4 text-emerald-500" /> : <Bookmark className="w-4 h-4" />}
          {isSaved ? (isBn ? 'সংরক্ষিত' : 'Saved') : isBn ? 'সংরক্ষণ করুন' : 'Save result'}
        </button>
      </div>
    </div>
  );
};

export default DeepfakeResult;
