import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { MessageSquare, Link as LinkIcon, Mail, Upload, ShieldAlert, ArrowRight, AlertTriangle, CheckCircle } from 'lucide-react';
import UploadZone from '@/components/scanner/UploadZone';
import { useLanguage } from '../context/LanguageContext';

const MODES = [
  { id: 'sms', label: 'SMS & WhatsApp', labelBn: 'এসএমএস ও হোয়াটসঅ্যাপ', icon: MessageSquare, color: '#F97316' },
  { id: 'url', label: 'Suspicious URL', labelBn: 'সন্দেহজনক লিংক', icon: LinkIcon, color: '#00D2C2' },
  { id: 'email', label: 'Email', labelBn: 'ইমেইল', icon: Mail, color: '#6366F1' },
  { id: 'file', label: 'Screenshot', labelBn: 'স্ক্রিনশট', icon: Upload, color: '#00E599' },
] as const;

const EXAMPLES = [
  'অভিনন্দন! আপনি বিকাশ থেকে ১০০০০ টাকা লটারি পুরস্কার পেয়েছেন। ভিজিট করুন http://bkash-bonus.top',
  'আপনার পার্সেল এয়ারপোর্টে আটকে আছে। ছাড়াতে আজই ৫০০০ টাকা এই বিকাশ নম্বরে পাঠান।',
  'আপনার নগদ অ্যাকাউন্ট সাময়িকভাবে স্থগিত করা হয়েছে। রিসেট করতে পিন টাইপ করুন।',
];

const panel: React.CSSProperties = { background: '#0F1714', border: '1px solid #1B2923', borderRadius: 18, padding: 24 };

/** Collects the message. The analysis and the verdict live on the result page. */
export default function ScamAlert() {
  const navigate = useNavigate();
  const { t } = useLanguage();
  const [mode, setMode] = useState<(typeof MODES)[number]['id']>('sms');
  const [text, setText] = useState('');
  const [file, setFile] = useState<File | null>(null);

  const ready = mode === 'file' ? file !== null : text.trim().length > 0;

  const scan = () => {
    if (!ready) return;
    if (mode === 'file') {
      // OCR reads the screenshot and the user confirms the text before scanning.
      navigate('/app/ocr-review', { state: { file, fromModule: 'scam' } });
    } else {
      navigate('/app/result/scam', { state: { content: text, type: 'text' } });
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 20, maxWidth: 1000, margin: '0 auto', width: '100%' }}>
      <div style={panel}>
        <h1 style={{ fontSize: 26, fontWeight: 900, color: '#fff', margin: 0 }}>{t('স্ক্যাম সতর্কতা', 'Scam Alert')}</h1>
        <p style={{ fontSize: 13.5, color: '#F97316', margin: '6px 0 0' }}>
          {t('ScamNet-BN মডেল দিয়ে সন্দেহজনক বার্তা যাচাই করুন।', 'Check a suspicious message with the ScamNet-BN model.')}
        </p>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))', gap: 12 }}>
        {MODES.map((m) => {
          const Icon = m.icon;
          const active = mode === m.id;
          return (
            <button
              key={m.id}
              onClick={() => { setMode(m.id); setText(''); setFile(null); }}
              style={{ padding: 14, borderRadius: 14, border: `1px solid ${active ? m.color : '#1B2923'}`, background: active ? '#0F1714' : '#080C0B', color: active ? '#fff' : '#8E9E97', display: 'flex', alignItems: 'center', gap: 10, cursor: 'pointer', fontSize: 13, fontWeight: 700 }}
            >
              <Icon size={18} style={{ color: m.color }} />
              {t(m.labelBn, m.label)}
            </button>
          );
        })}
      </div>

      <div style={{ ...panel, display: 'flex', flexDirection: 'column', gap: 18 }}>
        {mode === 'file' ? (
          <UploadZone onFileSelect={setFile} />
        ) : (
          <>
            <textarea
              value={text}
              onChange={(e) => setText(e.target.value)}
              aria-label={t('বার্তা', 'Message')}
              placeholder={t('বার্তা, লিংক বা ইমেইল এখানে পেস্ট করুন…', 'Paste the message, link or email here…')}
              rows={5}
              style={{ width: '100%', boxSizing: 'border-box', background: '#080C0B', border: '1px solid #1B2923', borderRadius: 14, padding: 14, color: '#fff', fontSize: 14, outline: 'none', resize: 'vertical', fontFamily: '"Noto Sans Bengali", Inter, sans-serif' }}
            />
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center' }}>
              <span style={{ fontSize: 11, color: '#8E9E97' }}>{t('উদাহরণ:', 'Examples:')}</span>
              {EXAMPLES.map((example, i) => (
                <button key={example} onClick={() => setText(example)} style={{ padding: '6px 12px', borderRadius: 20, border: '1px solid #1B2923', background: '#080C0B', color: '#F97316', fontSize: 11, cursor: 'pointer' }}>
                  {i + 1}
                </button>
              ))}
            </div>
          </>
        )}

        <button
          onClick={scan}
          disabled={!ready}
          style={{ padding: 14, borderRadius: 14, border: 'none', background: ready ? '#F97316' : '#1B2923', color: ready ? '#fff' : '#5A6E64', fontSize: 14, fontWeight: 800, cursor: ready ? 'pointer' : 'not-allowed', display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 8 }}
        >
          <ShieldAlert size={17} /> {t('যাচাই করুন', 'Check message')} <ArrowRight size={17} />
        </button>
      </div>

      <div style={{ background: 'rgba(245,158,11,0.06)', border: '1px solid rgba(245,158,11,0.2)', borderRadius: 14, padding: 18 }}>
        <p style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13, fontWeight: 700, color: '#FDE68A', margin: 0 }}>
          <AlertTriangle size={14} /> {t('মনে রাখুন', 'Remember')}
        </p>
        {[
          t('যাচাই না করা লিংকে কখনো পিন দেবেন না।', 'Never enter a PIN on a link you have not verified.'),
          t('বিকাশ বা নগদ কখনো ওটিপি বা পিন জানতে চায় না।', 'bKash and Nagad never ask for your OTP or PIN.'),
        ].map((tip) => (
          <p key={tip} style={{ display: 'flex', gap: 8, fontSize: 12.5, color: '#C8D3CE', margin: '8px 0 0' }}>
            <CheckCircle size={13} color="#00E599" style={{ flexShrink: 0, marginTop: 2 }} /> {tip}
          </p>
        ))}
      </div>
    </div>
  );
}
