import { useCallback, useEffect, useRef, useState } from 'react';
import { Mic, MicOff } from 'lucide-react';
import { api, errorText, sessionPath } from './api';
import { gatherIce } from './webrtc';

interface Call {
  controller: AbortController;
  stream?: MediaStream;
  peer?: RTCPeerConnection;
  timer?: ReturnType<typeof setTimeout>;
  id?: string;
}

export function AdminMicrophone({id, token, turn}: {id: string; token: string; turn: boolean}) {
  const [state, setState] = useState<'off' | 'connecting' | 'on'>('off');
  const [issue, setIssue] = useState('');
  const active = useRef<Call | null>(null);
  const path = sessionPath(id);

  const release = useCallback((call: Call) => {
    if (call.id) void api(`${path}/admin-audio/${call.id}`, {token, method: 'DELETE'}).catch(() => {});
  }, [path, token]);

  const close = useCallback(() => {
    const call = active.current;
    if (!call) return;
    active.current = null;
    clearTimeout(call.timer);
    call.controller.abort();
    call.stream?.getTracks().forEach(track => track.stop());
    call.peer?.close();
    release(call);
  }, [release]);

  useEffect(() => {
    function onHidden() {
      if (!document.hidden) return;
      close();
      setState('off');
    }
    document.addEventListener('visibilitychange', onHidden);
    return () => {
      document.removeEventListener('visibilitychange', onHidden);
      close();
    };
  }, [close]);

  async function toggle() {
    setIssue('');
    if (active.current) {
      close();
      setState('off');
      return;
    }
    const call = {controller: new AbortController()} as Call;
    active.current = call;
    const {signal} = call.controller;
    setState('connecting');

    function failed(message: string) {
      if (signal.aborted) return;
      close();
      setState('off');
      setIssue(message);
    }

    try {
      if (!navigator.mediaDevices?.getUserMedia) {
        failed('This browser does not have microphone access.');
        return;
      }
      const stream = await navigator.mediaDevices.getUserMedia({audio: {echoCancellation: true, noiseSuppression: true}});
      if (signal.aborted) {
        stream.getTracks().forEach(track => track.stop());
        return;
      }
      call.stream = stream;
      const [track] = stream.getAudioTracks();
      track.enabled = false;
      track.onended = () => failed('The microphone became unavailable.');
      const config = turn ? await api<RTCConfiguration>(`${path}/ice`, {token, signal}) : {iceServers: []};
      if (signal.aborted) return;
      const peer = new RTCPeerConnection(config);
      call.peer = peer;
      peer.addTransceiver(track, {direction: 'sendonly', streams: [stream]});
      peer.onconnectionstatechange = () => {
        if (signal.aborted) return;
        if (peer.connectionState === 'connected') {
          clearTimeout(call.timer);
          track.enabled = true;
          setState('on');
        } else if (['failed', 'disconnected', 'closed'].includes(peer.connectionState)) {
          failed('The microphone disconnected. Turn it on to try again.');
        }
      };
      await peer.setLocalDescription(await peer.createOffer());
      await gatherIce(peer, signal);
      const answer = await api<RTCSessionDescriptionInit & {call_id: string}>(`${path}/webrtc`, {
        token, method: 'POST', body: {sdp: peer.localDescription?.sdp, type: 'offer', role: 'admin_audio'},
      });
      call.id = answer.call_id;
      if (signal.aborted) {
        release(call);
        return;
      }
      call.timer = setTimeout(() => failed('The microphone connection timed out. Try again.'), 12_000);
      await peer.setRemoteDescription(answer);
    } catch (error) {
      failed(error instanceof DOMException && error.name === 'NotAllowedError'
        ? 'Allow microphone access in your browser and try again.' : errorText(error));
    }
  }

  return <div className="phone-mic">
    <button className={`button ${state === 'on' ? 'destructive' : 'secondary'}`} type="button"
      aria-pressed={state === 'on'} onClick={() => void toggle()}>
      {state === 'off' ? <Mic size={17}/> : <MicOff size={17}/>}
      {state === 'off' ? 'Turn mic on' : state === 'connecting' ? 'Cancel mic connection' : 'Turn mic off'}
    </button>
    <p role="status" className="muted">{issue || (state === 'on' ? 'This phone can hear you.' : '')}</p>
  </div>;
}
