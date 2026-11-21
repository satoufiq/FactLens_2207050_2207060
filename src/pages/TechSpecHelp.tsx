import { Link } from 'react-router-dom';
import { useLanguage } from '../context/LanguageContext';
import { MODELS } from '../data/models';

const card: React.CSSProperties = { background: '#0F1714', border: '1px solid #1B2923', borderRadius: 20, padding: 24 };
const body: React.CSSProperties = { fontSize: 13.5, color: '#C8D3CE', lineHeight: 1.65, margin: '8px 0 0' };

/** Help: what each result means and how to read it. */
export default function TechSpecHelp() {
  const { t } = useLanguage();

  const faq: [string, string][] = [
    [
      t('"অযাচাইকৃত" মানে কী?', 'What does "Unverified" mean?'),
      t(
        'পক্ষে বা বিপক্ষে যথেষ্ট প্রমাণ পাওয়া যায়নি। এর অর্থ দাবিটি মিথ্যা নয়।',
        'There was not enough evidence either way. It does not mean the claim is false.',
      ),
    ],
    [
      t('"আংশিক ফলাফল" মানে কী?', 'What does "Partial result" mean?'),
      t(
        'সিস্টেমের কোনো অংশ (সাধারণত মডেল) পাওয়া যায়নি। ফলাফলে বলা থাকে কোন অংশটি ছিল না।',
        'Part of the system, usually the model, was not available. The result says which part.',
      ),
    ],
    [
      t('"এআই লক্ষণ পাওয়া যায়নি" মানে কি ছবিটি আসল?', 'Does "No signs of AI generation found" mean the photo is real?'),
      t('না। মডেল কোনো ছবিকে আসল প্রমাণ করতে পারে না।', 'No. The model cannot prove that a photo is genuine.'),
    ],
    [
      t('স্ক্রিনশট কীভাবে যাচাই হয়?', 'How are screenshots checked?'),
      t(
        'ওসিআর লেখা বের করে, আপনি তা ঠিক করে নিশ্চিত করেন, তারপর মডেল সেই লেখা যাচাই করে।',
        'OCR reads the text, you correct and confirm it, and the model checks the confirmed text.',
      ),
    ],
    [
      t('আমার আপলোড করা ছবি কতদিন থাকে?', 'How long is my uploaded image kept?'),
      t(
        'ছবিটি ২৪ ঘণ্টা পর মুছে যায়; শুধু ফলাফল থাকে। ইতিহাস থেকে স্ক্যান মুছলে সঙ্গে সঙ্গে ছবিও মুছে যায়।',
        'It is deleted after 24 hours and only the result stays. Deleting a scan in History deletes its image at once.',
      ),
    ],
  ];

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 20, maxWidth: 900, margin: '0 auto', width: '100%', paddingBottom: 48 }}>
      <h1 style={{ fontSize: 28, fontWeight: 900, color: '#FFFFFF', margin: 0 }}>{t('সাহায্য', 'Help')}</h1>

      {MODELS.map((m) => (
        <div key={m.name} style={{ ...card, borderColor: `${m.color}66` }}>
          <h2 style={{ fontSize: 17, fontWeight: 900, color: '#FFFFFF', margin: 0 }}>{t(m.moduleBn, m.module)}</h2>
          <p style={{ ...body, color: m.color, fontWeight: 700 }}>{t(m.answersBn, m.answers)}</p>
          <p style={body}>{t(m.decidesBn, m.decides)}</p>
        </div>
      ))}

      {faq.map(([q, a]) => (
        <div key={q} style={card}>
          <h2 style={{ fontSize: 15, fontWeight: 800, color: '#FFFFFF', margin: 0 }}>{q}</h2>
          <p style={body}>{a}</p>
        </div>
      ))}

      <Link to="/app/architecture" style={{ color: '#00E599', fontWeight: 700, fontSize: 13 }}>
        {t('সিস্টেমটি কীভাবে তৈরি', 'How the system is built')}
      </Link>
    </div>
  );
}
