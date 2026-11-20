import { Link } from 'react-router-dom';
import { useLanguage } from '../context/LanguageContext';
import { MODELS } from '../data/models';

const card: React.CSSProperties = { background: '#0F1714', border: '1px solid #1B2923', borderRadius: 20, padding: 24 };

/** Public walkthrough of the three checks. */
export default function HowItWorks() {
  const { lang, setLang, t } = useLanguage();

  const steps: [string, string][] = [
    [
      t('১. লেখা, স্ক্রিনশট বা ছবি দিন', '1. Submit text, a screenshot or an image'),
      t('স্ক্রিনশটের লেখা ওসিআর দিয়ে পড়া হয় এবং আপনি নিশ্চিত করেন।', 'Text in a screenshot is read by OCR, and you confirm it.'),
    ],
    [
      t('২. মডেল বিশ্লেষণ করে', '2. The model analyses it'),
      t('প্রতিটি মডিউলের নিজস্ব প্রশিক্ষিত মডেল আছে।', 'Each module has its own trained model.'),
    ],
    [
      t('৩. ফলাফল ও কারণ দেখুন', '3. See the result and why'),
      t('ফলাফলে মডেলের আস্থা, সংগৃহীত প্রমাণ ও সীমাবদ্ধতা দেখানো হয়।', 'The result shows the model\'s confidence, the evidence found and the limits of the check.'),
    ],
  ];

  return (
    <div style={{ minHeight: '100vh', background: '#060A09', color: '#E2E8E5', fontFamily: 'Inter, sans-serif' }}>
      <div style={{ maxWidth: 1000, margin: '0 auto', padding: '24px 16px 64px', display: 'flex', flexDirection: 'column', gap: 20 }}>
        <nav style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
          <Link to="/" style={{ fontSize: 20, fontWeight: 900, color: '#FFFFFF', textDecoration: 'none' }}>FactLens</Link>
          <div style={{ display: 'flex', gap: 18, alignItems: 'center', fontSize: 13, fontWeight: 700 }}>
            <Link to="/architecture" style={{ color: '#8E9E97', textDecoration: 'none' }}>{t('আর্কিটেকচার', 'Architecture')}</Link>
            <button onClick={() => setLang(lang === 'bn' ? 'en' : 'bn')} style={{ background: 'none', border: '1px solid #1B2923', borderRadius: 99, color: '#00E599', padding: '6px 14px', cursor: 'pointer', fontWeight: 700 }}>
              {lang === 'bn' ? 'English' : 'বাংলা'}
            </button>
            <Link to="/app" style={{ background: '#00E599', color: '#000', padding: '8px 18px', borderRadius: 99, textDecoration: 'none', fontWeight: 800 }}>
              {t('শুরু করুন', 'Open FactLens')}
            </Link>
          </div>
        </nav>

        <h1 style={{ fontSize: 34, fontWeight: 900, color: '#FFFFFF', margin: '16px 0 0' }}>{t('যেভাবে কাজ করে', 'How it works')}</h1>

        {steps.map(([title, text]) => (
          <div key={title} style={card}>
            <h2 style={{ fontSize: 17, fontWeight: 900, color: '#FFFFFF', margin: 0 }}>{title}</h2>
            <p style={{ fontSize: 14, color: '#C8D3CE', margin: '8px 0 0', lineHeight: 1.6 }}>{text}</p>
          </div>
        ))}

        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: 16 }}>
          {MODELS.map((m) => (
            <div key={m.name} style={{ ...card, borderColor: `${m.color}66` }}>
              <h3 style={{ fontSize: 16, fontWeight: 900, color: '#FFFFFF', margin: 0 }}>{t(m.moduleBn, m.module)}</h3>
              <p style={{ fontSize: 13, color: m.color, fontWeight: 700, margin: '6px 0 0' }}>{t(m.answersBn, m.answers)}</p>
              <p style={{ fontSize: 13, color: '#C8D3CE', margin: '8px 0 0', lineHeight: 1.6 }}>{t(m.decidesBn, m.decides)}</p>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
