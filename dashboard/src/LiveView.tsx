import { useEffect, useRef, useState } from 'react';
import { Camera, CirclePlay, ShieldCheck, Square } from 'lucide-react';
import { api, errorText, isAccessError, previewFrame, sessionPath, type Capabilities, type Session } from './api';
import { LiveQuestionAudio } from './LiveQuestionAudio';

interface Connection {
  peer?: RTCPeerConnection;
  controller: AbortController;
  timer?: ReturnType<typeof setTimeout>;
  frameRequest?: number;
  usingFramePreview?: boolean;
  frameUrl?: string;
}

function gatherIce(peer: RTCPeerConnection, signal: AbortSignal) {
  if (peer.iceGatheringState === 'complete') return Promise.resolve();
  return new Promise<void>((resolve, reject) => {
    function end(error?: Error) {
      clearTimeout(timeout);
      peer.removeEventListener('icegatheringstatechange', check);
      signal.removeEventListener('abort', cancel);
      if (error) reject(error); else resolve();
    }
    function check() {
      if (peer.iceGatheringState === 'complete') end();
    }
    function cancel() { end(new DOMException('Connection canceled.', 'AbortError')); }
    const timeout = setTimeout(() => end(new Error('Live connection timed out. Try again.')), 12_000);
    peer.addEventListener('icegatheringstatechange', check);
    signal.addEventListener('abort', cancel, {once:true});
    if (signal.aborted) cancel(); else check();
  });
}

export function LiveView({session, token, capabilities, onAccessLost}: {
  session: Session;
  token: string;
  capabilities: Capabilities;
  onAccessLost: (error: unknown) => void;
}) {
  const [opening, setOpening] = useState(false);
  const [playing, setPlaying] = useState(false);
  const [failure, setFailure] = useState('');
  const [frameUrl, setFrameUrl] = useState('');
  const video = useRef<HTMLVideoElement>(null);
  const connection = useRef<Connection | null>(null);

  function close() {
    const active = connection.current;
    connection.current = null;
    clearTimeout(active?.timer);
    active?.controller.abort();
    active?.peer?.close();
    if (active?.frameUrl) URL.revokeObjectURL(active.frameUrl);
    if (video.current) {
      if (active?.frameRequest !== undefined) video.current.cancelVideoFrameCallback(active.frameRequest);
      video.current.srcObject = null;
    }
  }

  function stop() {
    close();
    setOpening(false);
    setPlaying(false);
    setFrameUrl('');
  }

  useEffect(() => close, []);
  useEffect(() => {
    if (!session.streaming) {
      close();
      setOpening(false);
      setPlaying(false);
      setFrameUrl('');
    }
  }, [session.streaming]);

  async function start() {
    if (connection.current) return;
    const active: Connection = {controller: new AbortController()};
    connection.current = active;
    const signal = active.controller.signal;
    setFailure('');
    setOpening(true);
    const path = sessionPath(session.id);
    async function startFramePreview() {
      if (signal.aborted || active.usingFramePreview) return;
      active.usingFramePreview = true;
      clearTimeout(active.timer);
      active.peer?.close();
      if (video.current) {
        if (active.frameRequest !== undefined) video.current.cancelVideoFrameCallback(active.frameRequest);
        active.frameRequest = undefined;
        video.current.srcObject = null;
      }
      setPlaying(false);
      setOpening(true);
      let emptyResponses = 0;
      try {
        while (!signal.aborted) {
          const frame = await previewFrame(session.id, token, signal);
          if (signal.aborted) return;
          if (active.frameUrl) URL.revokeObjectURL(active.frameUrl);
          active.frameUrl = frame ? URL.createObjectURL(frame) : undefined;
          setFrameUrl(active.frameUrl ?? '');
          setOpening(!frame);
          emptyResponses = frame ? 0 : emptyResponses + 1;
          if (emptyResponses >= 5) throw new Error('No protected frame is reaching the server. Check that the phone camera is still running.');
          await new Promise(resolve => setTimeout(resolve, 1_000));
        }
      } catch (error) {
        if (signal.aborted) return;
        stop();
        if (isAccessError(error)) onAccessLost(error);
        else setFailure(error instanceof Error ? error.message : errorText(error));
      }
    }
    try {
      const config = capabilities.webrtc_turn
        ? await api<RTCConfiguration>(`${path}/ice`, {token, signal})
        : {iceServers: []};
      if (signal.aborted) return;
      const peer = new RTCPeerConnection(config);
      active.peer = peer;
      peer.addTransceiver('video', {direction:'recvonly'});
      peer.ontrack = ({streams, track}) => {
        const player = video.current;
        if (signal.aborted || active.usingFramePreview || !player || track.kind !== 'video') return;
        function showPlayback() {
          if (signal.aborted || active.usingFramePreview) return;
          clearTimeout(active.timer);
          setPlaying(true);
          setOpening(false);
        }
        if (typeof player.requestVideoFrameCallback === 'function') {
          active.frameRequest = player.requestVideoFrameCallback(showPlayback);
        } else {
          player.addEventListener('playing', showPlayback, {once: true, signal});
        }
        player.srcObject = streams[0] ?? new MediaStream([track]);
        void player.play().catch(() => {
          if (!signal.aborted) void startFramePreview();
        });
      };
      peer.onconnectionstatechange = () => {
        if (signal.aborted || !['failed', 'disconnected', 'closed'].includes(peer.connectionState)) return;
        void startFramePreview();
      };
      await peer.setLocalDescription(await peer.createOffer());
      await gatherIce(peer, signal);
      const answer = await api<RTCSessionDescriptionInit>(`${path}/webrtc`, {
        token, signal, method: 'POST',
        body: {sdp: peer.localDescription?.sdp, type: 'offer', role: 'viewer'},
      });
      if (signal.aborted) return;
      active.timer = setTimeout(() => {
        if (connection.current !== active) return;
        void startFramePreview();
      }, 12_000);
      await peer.setRemoteDescription(answer);
    } catch (error) {
      if (signal.aborted) return;
      if (isAccessError(error)) {
        stop();
        onAccessLost(error);
      } else {
        void startFramePreview();
      }
    }
  }

  const live = session.streaming && (playing || Boolean(frameUrl));
  return <section className="panel camera-panel" aria-labelledby="camera-title">
    <header className="panel-heading">
      <div className="panel-title"><Camera size={18}/><h2 id="camera-title">Live camera</h2></div>
      <span className={session.streaming ? 'badge badge-live' : 'badge'}><i/>{session.streaming ? 'Live session' : 'Camera off'}</span>
    </header>
    <div className="camera-stage">
      <video ref={video} autoPlay muted playsInline aria-label="Protected camera stream" hidden={!session.streaming || Boolean(frameUrl) || (!opening && !playing)}/>
      {live && frameUrl && <img className="camera-frame" src={frameUrl} alt="Latest protected camera frame"/>}
      {!live && <div className="camera-empty">
        <Camera size={28} strokeWidth={1.5}/>
        <strong>{!session.streaming ? 'Camera is off' : opening ? 'Connecting to live view…' : 'Live view ready'}</strong>
        <span>{session.streaming
          ? opening ? 'Waiting for the first video frame from this phone.' : 'Open the protected feed from this phone.'
          : 'Recent photos and answers are available below.'}</span>
        {session.streaming && <button className="button light small" disabled={opening || !capabilities.webrtc} onClick={() => void start()}><CirclePlay size={17}/> Open live view</button>}
      </div>}
      {live && <span className="live-overlay"><i/> {frameUrl ? 'FRAME PREVIEW' : 'PLAYING'}</span>}
    </div>
    <footer className="camera-footer">
      <span><ShieldCheck size={16}/> Faces covered by WorldLens</span>
      {live && <button className="button quiet small" onClick={stop}><Square size={13}/> Close live view</button>}
      {!live && opening && <button className="button quiet small" onClick={stop}>Cancel connection</button>}
    </footer>
    {session.streaming && session.question_audio && <LiveQuestionAudio
      key={session.id} id={session.id} token={token} onAccessLost={onAccessLost}/>}
    {failure && <p className="inline-error" role="alert">{failure}</p>}
  </section>;
}
