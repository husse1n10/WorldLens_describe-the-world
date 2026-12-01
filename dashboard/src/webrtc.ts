export function gatherIce(peer: RTCPeerConnection, signal: AbortSignal) {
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
