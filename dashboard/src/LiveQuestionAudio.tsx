import { useEffect, useRef, useState } from 'react';
import { Mic, VolumeX } from 'lucide-react';
import { errorText, isAccessError, liveQuestionAudio } from './api';

const SAMPLE_RATE = 16_000;

export function LiveQuestionAudio({id, token, onAccessLost}: {
  id: string;
  token: string;
  onAccessLost: (error: unknown) => void;
}) {
  const connection = useRef<{ controller: AbortController; context: AudioContext } | null>(null);
  const [listening, setListening] = useState(false);
  const [issue, setIssue] = useState('');

  function close() {
    const active = connection.current;
    if (!active) return;
    connection.current = null;
    active.controller.abort();
    void active.context.close().catch(() => {});
  }

  useEffect(() => close, []);

  async function toggle() {
    if (connection.current) {
      close();
      setListening(false);
      return;
    }
    setIssue('');
    if (!window.AudioContext) {
      setIssue('Live microphone playback is unavailable in this browser.');
      return;
    }
    let context: AudioContext;
    try {
      context = new AudioContext();
    } catch {
      setIssue('Live microphone playback is unavailable in this browser.');
      return;
    }
    const controller = new AbortController();
    const {signal} = controller;
    connection.current = {context, controller};
    setListening(true);
    const startup = window.setTimeout(() => controller.abort(), 10_000);
    try {
      await context.resume();
      const stream = await liveQuestionAudio(id, token, signal);
      window.clearTimeout(startup);
      const reader = stream.getReader();
      let nextTime = 0;
      let lowByte: number | undefined;
      while (!signal.aborted) {
        const {done, value} = await reader.read();
        if (done || signal.aborted) break;
        if (!value.byteLength) continue;
        const carry = lowByte === undefined ? 0 : 1;
        const count = Math.floor((value.byteLength + carry) / 2);
        const startByte = lowByte;
        lowByte = (value.byteLength + carry) % 2 ? value.at(-1) : undefined;
        const heartbeat = count === 1 && !carry && value.byteLength === 2 && value[0] === 0 && value[1] === 0;
        if (!count || heartbeat || context.state !== 'running' || nextTime > context.currentTime + 0.4) continue;

        const buffer = context.createBuffer(1, count, SAMPLE_RATE);
        const channel = buffer.getChannelData(0);
        let index = 0;
        if (startByte !== undefined) {
          const sample = startByte | (value[0] << 8);
          channel[index++] = ((sample << 16) >> 16) / 32768;
        }
        const pcm = new DataView(value.buffer, value.byteOffset, value.byteLength);
        for (let offset = carry; index < count; offset += 2) {
          channel[index++] = pcm.getInt16(offset, true) / 32768;
        }
        const source = context.createBufferSource();
        source.buffer = buffer;
        source.connect(context.destination);
        nextTime = Math.max(context.currentTime + 0.06, nextTime);
        source.start(nextTime);
        nextTime += buffer.duration;
      }
      if (!signal.aborted) setIssue('The phone microphone connection ended.');
    } catch (error) {
      if (connection.current?.controller !== controller) return;
      if (isAccessError(error)) onAccessLost(error);
      else setIssue(signal.aborted ? 'The phone microphone connection timed out.' : errorText(error));
    } finally {
      window.clearTimeout(startup);
      if (connection.current?.controller === controller) {
        close();
        setListening(false);
      }
    }
  }

  return <div className="phone-mic">
    <button type="button" className="button secondary" onClick={() => void toggle()}>
      {listening ? <VolumeX size={16} aria-hidden="true"/> : <Mic size={16} aria-hidden="true"/>}
      {listening ? 'Stop listening' : 'Listen to phone mic'}
    </button>
    <p role="status" className="muted">{issue || (listening ? 'You’ll hear the phone while it records a question.' : '')}</p>
  </div>;
}
