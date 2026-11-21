import { Link } from 'react-router-dom';
import { MODELS } from '../data/models';

const card: React.CSSProperties = { background: '#0F1714', border: '1px solid #1B2923', borderRadius: 20, padding: 24 };
const heading: React.CSSProperties = { fontSize: 18, fontWeight: 900, color: '#FFFFFF', margin: 0 };
const body: React.CSSProperties = { fontSize: 13, color: '#C8D3CE', lineHeight: 1.6, margin: 0 };

const STEPS = [
  'The browser sends text, a screenshot or an image to one of four APIs: identity, rumour, scam or image.',
  'The API stores a PENDING scan, queues it in Redis and returns a scan id at once.',
  'A worker that already holds the model in memory runs the analysis.',
  'The verdict, the model version and its raw output are written to PostgreSQL.',
  'The browser polls the scan until it is finished, and shows the result with its reasons.',
];

const FACTS: [string, string][] = [
  ['Frontend', 'React, TypeScript, Vite'],
  ['APIs', 'FastAPI, four services sharing one library'],
  ['Queue', 'Celery with Redis'],
  ['Database', 'PostgreSQL'],
  ['Models', 'PyTorch on CPU, one copy per worker'],
  ['Screenshots', 'EasyOCR (Bangla and English), Tesseract as fallback; the user confirms the text'],
  ['Evidence search', 'DuckDuckGo news and web search'],
];

/** How the system is built. Every statement here describes code that exists. */
export default function Architecture() {
  return (
    <div style={{ background: '#060A09', minHeight: '100%' }}>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 20, maxWidth: 1000, margin: '0 auto', padding: '24px 16px 48px' }}>
        <div style={card}>
          <h1 style={{ fontSize: 28, fontWeight: 900, color: '#FFFFFF', margin: 0 }}>System architecture</h1>
          <p style={{ ...body, color: '#00E599', marginTop: 6 }}>তিনটি মডেল, একটি প্ল্যাটফর্ম — সিস্টেমটি যেভাবে কাজ করে।</p>
        </div>

        <div style={card}>
          <h2 style={heading}>From upload to result</h2>
          <ol style={{ ...body, paddingLeft: 20, marginTop: 12 }}>
            {STEPS.map((s) => (
              <li key={s} style={{ marginBottom: 6 }}>{s}</li>
            ))}
          </ol>
        </div>

        {MODELS.map((m) => (
          <div key={m.name} style={{ ...card, borderColor: `${m.color}66` }}>
            <h2 style={heading}>
              {m.module} <span style={{ color: m.color }}>· {m.name}</span>
            </h2>
            <p style={{ ...body, fontFamily: 'monospace', color: '#8E9E97', marginTop: 4 }}>{m.base}</p>
            <p style={{ ...body, marginTop: 10 }}><strong>Decides:</strong> {m.decides}</p>
            <p style={{ ...body, marginTop: 8 }}><strong>Also shown:</strong> {m.alsoShown}</p>
            <p style={{ ...body, marginTop: 8 }}><strong>Measured:</strong> {m.evaluation}</p>
            <p style={{ ...body, marginTop: 8, color: '#FBBF24' }}><strong>Known weakness:</strong> {m.weakness}</p>
          </div>
        ))}

        <div style={card}>
          <h2 style={heading}>When a model is unavailable</h2>
          <p style={{ ...body, marginTop: 10 }}>
            Nothing imitates it. A scam check says it could not be analyzed; the other checks finish marked Partial and say
            which model was missing. Every inference, including a missing one, is recorded with its model version, so any past verdict can be traced.
          </p>
        </div>

        <div style={card}>
          <h2 style={heading}>Technology</h2>
          <dl style={{ margin: '12px 0 0' }}>
            {FACTS.map(([k, v]) => (
              <div key={k} style={{ display: 'flex', gap: 16, padding: '6px 0', borderBottom: '1px solid #1B2923' }}>
                <dt style={{ ...body, width: 130, flexShrink: 0, color: '#8E9E97' }}>{k}</dt>
                <dd style={{ ...body }}>{v}</dd>
              </div>
            ))}
          </dl>
        </div>

        <Link to="/app" style={{ alignSelf: 'flex-start', background: '#00E599', color: '#000', fontWeight: 800, fontSize: 13, padding: '12px 22px', borderRadius: 99, textDecoration: 'none' }}>
          Open FactLens
        </Link>
      </div>
    </div>
  );
}
