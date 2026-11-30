import { useEffect, useRef, useState } from 'react';
import { Square, Volume2 } from 'lucide-react';
import { expiresLater, type Question } from './api';

const locales = {
  en: { name: 'English', preferred: 'en-US' },
  fr: { name: 'French', preferred: 'fr-FR' },
  ar: { name: 'Arabic', preferred: 'ar-LB' },
};

export function ReadAloud({text, language, expires}: {
  text: string;
  language: Question['language'];
  expires: string;
}) {
  const active = useRef<{ utterance: SpeechSynthesisUtterance; expiryTimer: number } | null>(null);
  const [playing, setPlaying] = useState(false);
  const [issue, setIssue] = useState('');

  function release() {
    if (!active.current) return false;
    window.clearTimeout(active.current.expiryTimer);
    active.current = null;
    return true;
  }

  function cancel() {
    if (release()) window.speechSynthesis.cancel();
  }

  useEffect(() => {
    // Some browsers populate the voice list after its first read.
    window.speechSynthesis?.getVoices();
    return cancel;
  }, []);

  function toggle() {
    if (active.current) {
      cancel();
      setPlaying(false);
      return;
    }

    setIssue('');
    const engine = window.speechSynthesis;
    if (!engine || !window.SpeechSynthesisUtterance) {
      setIssue('Read aloud is unavailable in this browser.');
      return;
    }
    if (!expiresLater(expires)) {
      setIssue('This answer has expired.');
      return;
    }

    const code = language ?? (/\p{Script=Arabic}/u.test(text) ? 'ar' : 'en');
    const locale = locales[code];
    const voices = engine.getVoices().filter(voice =>
      voice.localService && voice.lang.toLowerCase().split(/[-_]/)[0] === code,
    );
    const voice = voices.find(item => item.lang.toLowerCase() === locale.preferred.toLowerCase()) ?? voices[0];
    if (!voice) {
      setIssue(`No ${locale.name} voice is available. Add one in your device’s speech settings.`);
      return;
    }

    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = voice.lang;
    utterance.voice = voice;
    function finish(message = '') {
      if (active.current?.utterance !== utterance) return;
      release();
      setPlaying(false);
      setIssue(message);
    }

    utterance.onend = () => finish();
    utterance.onerror = () => finish('Playback stopped. Try Read aloud again.');
    const expiryTimer = window.setTimeout(() => {
      cancel();
      setPlaying(false);
      setIssue('This answer has expired.');
    }, Date.parse(expires) - Date.now());
    active.current = { utterance, expiryTimer };
    setPlaying(true);
    try {
      engine.speak(utterance);
    } catch {
      finish('Playback could not start. Try Read aloud again.');
    }
  }

  const Icon = playing ? Square : Volume2;
  return <div className="read-aloud">
    <button type="button" className="button secondary" onClick={toggle}>
      <Icon size={16} aria-hidden="true"/> {playing ? 'Stop reading' : 'Read aloud'}
    </button>
    {issue && <p role="status" className="muted">{issue}</p>}
  </div>;
}
