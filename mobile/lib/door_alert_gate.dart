class DoorAlertGate {
  int? _lastFrame;
  int? _lastClosedFrame;
  bool _previousWasClosed = false;
  bool _announced = false;

  bool observe({required int capturedMs, required bool closed, required bool canSpeak}) {
    final previous = _lastFrame;
    if (previous != null && capturedMs <= previous) return false;
    _lastFrame = capturedMs;
    final lastClosed = _lastClosedFrame;
    if (lastClosed == null || capturedMs - lastClosed > 2200) {
      _announced = false;
      _previousWasClosed = false;
    }
    final confirmed = closed && _previousWasClosed;
    _previousWasClosed = closed;
    if (closed) _lastClosedFrame = capturedMs;
    if (!confirmed || _announced || !canSpeak) return false;
    _announced = true;
    return true;
  }

  void reset() {
    _lastFrame = _lastClosedFrame = null;
    _previousWasClosed = _announced = false;
  }
}
