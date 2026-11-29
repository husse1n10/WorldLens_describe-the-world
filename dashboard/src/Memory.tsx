import { useEffect, useState } from 'react';
import { Camera, Clock3, Image, MessageCircle, Search, X } from 'lucide-react';
import { displayDate, displayTime, errorText, expiresLater, image, isAccessError, type Capture, type Question } from './api';

export type MemoryItem =
  | { id: string; kind: 'photo'; time: string; expires: string | null; title: string; detail: string; photo: string }
  | { id: string; kind: 'question'; time: string; expires: string; title: string; detail: string; photo: string | null };

export function buildMemory(captures: Capture[], questions: Question[]) {
  const photos: MemoryItem[] = captures.filter(capture => capture.status === 'completed').map(capture => ({
    id: capture.id, kind: 'photo', time: capture.captured_at, expires: capture.expires_at, photo: capture.id,
    title: capture.mode === 'read' ? 'Sign reading' : capture.mode === 'find' ? 'Object search' : 'Protected scene capture',
    detail: capture.result?.description || capture.result?.text || capture.result?.ocr_text?.join(' · ') || 'Scene capture',
  }));
  const answers: MemoryItem[] = questions.map(question => ({
    id: question.id, kind: 'question', time: question.created_at, expires: question.expires_at,
    title: question.question, detail: question.answer, photo: question.analysis_id,
  }));
  return [...photos, ...answers].filter(item => expiresLater(item.expires))
    .sort((a, b) => Date.parse(b.time) - Date.parse(a.time));
}

function Photo({id, token, onAccessLost}: {id: string; token: string; onAccessLost: (error: unknown) => void}) {
  const [url, setUrl] = useState('');
  const [issue, setIssue] = useState('');
  useEffect(() => {
    let objectUrl: string | undefined;
    const controller = new AbortController();
    void image(id, token, controller.signal).then(blob => {
      if (controller.signal.aborted) return;
      objectUrl = URL.createObjectURL(blob);
      setUrl(objectUrl);
    }).catch(error => {
      if (controller.signal.aborted) return;
      setIssue(errorText(error));
      if (isAccessError(error)) onAccessLost(error);
    });
    return () => {
      controller.abort();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [id, token, onAccessLost]);

  return issue ? <p role="status" className="muted">{issue}</p> : url
    ? <img className="memory-photo" src={url} alt="Protected photo from the selected session"/>
    : <p role="status" className="muted">Loading the protected photo…</p>;
}

export function Memory({items, ready, token, onAccessLost}: {
  items: MemoryItem[];
  ready: boolean;
  token: string;
  onAccessLost: (error: unknown) => void;
}) {
  const [filter, setFilter] = useState<'all' | 'photo' | 'question'>('all');
  const [query, setQuery] = useState('');
  const [detail, setDetail] = useState<string | null>(null);
  const needle = query.trim().toLocaleLowerCase();
  const rows = items.filter(item => (filter === 'all' || item.kind === filter) &&
    (!needle || `${item.title} ${item.detail}`.toLocaleLowerCase().includes(needle)));
  const selected = items.find(item => item.id === detail);

  return <section className="panel memory" id="memory" aria-labelledby="memory-title">
    <div className="panel-heading memory-head">
      <div>
        <div className="panel-title"><Clock3 size={18}/><h2 id="memory-title">Session memory</h2></div>
        <p className="muted">Protected photos and questions from this session.</p>
      </div>
      <label className="search">
        <Search size={17}/><input aria-label="Search session memory" placeholder="Search memory" value={query}
          onChange={event => setQuery(event.currentTarget.value)}/>
      </label>
    </div>
    <div className="memory-toolbar" aria-label="Filter session memory" role="group">
      <button aria-pressed={filter === 'all'} onClick={() => setFilter('all')}>All activity</button>
      <button aria-pressed={filter === 'photo'} onClick={() => setFilter('photo')}><Image size={15}/> Photos</button>
      <button aria-pressed={filter === 'question'} onClick={() => setFilter('question')}><MessageCircle size={15}/> Questions</button>
    </div>
    {!ready ? <p className="memory-empty" role="status">Loading session memory…</p>
      : rows.length === 0 ? <p className="memory-empty" role="status">{items.length ? 'No activity matches these filters.' : 'No saved activity in this session yet.'}</p>
      : <ul className="memory-list">{rows.map(item => {
        const Icon = item.kind === 'photo' ? Image : MessageCircle;
        return <li key={item.id}>
          <button className="memory-row" onClick={() => setDetail(selected?.id === item.id ? null : item.id)}
            aria-expanded={selected?.id === item.id}>
            <span className="memory-icon"><Icon size={17}/></span>
            <span className="memory-copy"><strong dir="auto">{item.title}</strong><span dir="auto">{item.detail}</span></span>
            <time dateTime={item.time}>{displayDate(item.time)} · {displayTime(item.time)}</time>
          </button>
          {selected?.id === item.id && <div className="memory-detail">
            <div className="detail-top"><p dir="auto">{item.detail}</p>
              <button className="icon-button" aria-label="Close activity details" onClick={() => setDetail(null)}><X size={17}/></button>
            </div>
            {item.photo ? <Photo key={item.photo} id={item.photo} token={token} onAccessLost={onAccessLost}/>
              : <p className="muted"><Camera size={15}/> No photo is linked to this answer.</p>}
          </div>}
        </li>;
      })}</ul>}
  </section>;
}
