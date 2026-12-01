import { useEffect, useRef, useState } from 'react';
import { BellRing, Volume2, VolumeX } from 'lucide-react';
import { api, ApiError, displayTime, errorText, sessionPath, type Items } from './api';
import { usePolling } from './usePolling';

interface EmergencyAlert {
  id: string;
  session_id: string;
  owner: string;
  created_at: string;
}

function playAlarm(context: AudioContext) {
  const rate = context.sampleRate;
  const buffer = context.createBuffer(1, rate * 3, rate);
  const samples = buffer.getChannelData(0);
  for (const [offset, pitch] of [[0, 740], [0.34, 990], [0.68, 740]]) {
    for (let i = 0; i < rate * 0.25; i++) {
      const time = i / rate;
      const envelope = Math.min(time * 60, (0.25 - time) * 40, 1);
      samples[Math.round(rate * offset) + i] = 0.25 * envelope * Math.sin(2 * Math.PI * pitch * time);
    }
  }
  const source = context.createBufferSource();
  source.buffer = buffer;
  source.loop = true;
  source.connect(context.destination);
  source.start();
  return source;
}

export function EmergencyAlerts({token, onExpired, onSelect}: {
  token: string; onExpired: () => void; onSelect: (sessionId: string) => void;
}) {
  const [alerts, setAlerts] = useState<EmergencyAlert[]>([]);
  const [armed, setArmed] = useState(false);
  const [pollIssue, setPollIssue] = useState('');
  const [issue, setIssue] = useState('');
  const [refresh, setRefresh] = useState(0);
  const [acknowledging, setAcknowledging] = useState(false);
  const audio = useRef<AudioContext | null>(null);
  const ringing = alerts.length > 0;

  usePolling(true, String(refresh), async signal => {
    try {
      const response = await api<Items<EmergencyAlert>>('/admin/emergency-alerts', {token, signal});
      if (signal.aborted) return;
      setAlerts(response.items);
      setPollIssue('');
    } catch (error) {
      if (signal.aborted) return;
      if (error instanceof ApiError && error.status === 401) onExpired();
      else setPollIssue('Emergency alert connection unavailable. Retrying…');
    }
  }, 1500);

  useEffect(() => () => {
    const context = audio.current;
    audio.current = null;
    if (context) void context.close().catch(() => {});
  }, []);

  useEffect(() => {
    if (!armed || !ringing || !audio.current) return;
    const source = playAlarm(audio.current);
    return () => {source.stop(); source.disconnect();};
  }, [armed, ringing]);

  async function enableSound() {
    setIssue('');
    try {
      const context = audio.current ?? new AudioContext();
      audio.current = context;
      context.onstatechange = () => setArmed(context.state === 'running');
      await context.resume();
      setArmed(context.state === 'running');
    } catch {
      setIssue('Alarm sound could not start. Check your browser audio settings.');
    }
  }

  async function acknowledge(alert: EmergencyAlert) {
    setAcknowledging(true);
    setIssue('');
    try {
      await api(`${sessionPath(alert.session_id)}/emergency/${alert.id}`, {token, method: 'DELETE'});
      setAlerts(items => items.filter(item => item.id !== alert.id));
      setRefresh(value => value + 1);
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) onExpired();
      else setIssue(errorText(error));
    } finally {
      setAcknowledging(false);
    }
  }

  return <section className={`emergency-alerts${ringing ? ' emergency-active' : ''}`} aria-label="Emergency alerts">
    <div className="emergency-row">
      {armed ? <span className="badge connected"><Volume2 size={16}/> Alarm sound enabled</span>
        : <button className="button secondary small" onClick={() => void enableSound()}><VolumeX size={16}/> Enable alarm sound</button>}
      {pollIssue && <span role="status">{pollIssue}</span>}
      {issue && <span role="alert">{issue}</span>}
    </div>
    {ringing && <ul>{alerts.map(alert => <li className="emergency-row" key={alert.id}>
      <strong role="alert"><BellRing size={19}/> Emergency alert from {alert.owner} · {displayTime(alert.created_at)}</strong>
      <button className="button secondary small" onClick={() => onSelect(alert.session_id)}>Open session</button>
      <button className="button destructive small" disabled={acknowledging} onClick={() => void acknowledge(alert)}>Acknowledge</button>
    </li>)}</ul>}
  </section>;
}
