package org.worldlens.assistant

import android.content.Context
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.awaitCancellation
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import org.webrtc.Camera2Enumerator
import org.webrtc.CameraVideoCapturer
import org.webrtc.CapturerObserver
import org.webrtc.DataChannel
import org.webrtc.DefaultVideoDecoderFactory
import org.webrtc.DefaultVideoEncoderFactory
import org.webrtc.EglBase
import org.webrtc.IceCandidate
import org.webrtc.MediaConstraints
import org.webrtc.MediaStream
import org.webrtc.PeerConnection
import org.webrtc.PeerConnectionFactory
import org.webrtc.RtpTransceiver
import org.webrtc.SdpObserver
import org.webrtc.SessionDescription
import org.webrtc.SurfaceTextureHelper
import org.webrtc.VideoCapturer
import org.webrtc.VideoFrame
import org.webrtc.VideoSource
import org.webrtc.VideoTrack

internal class CameraPublisher(private val context: Context) {
    val snapshots = CameraSnapshots()
    var preview: LocalCameraPreview? = null
        private set
    private var egl: EglBase? = null
    private var factory: PeerConnectionFactory? = null
    private var texture: SurfaceTextureHelper? = null
    private var source: VideoSource? = null
    private var track: VideoTrack? = null
    private var capturer: VideoCapturer? = null
    private var peer: PeerConnection? = null

    private val firstFrame = CompletableDeferred<Unit>()
    private val gatheringComplete = CompletableDeferred<Unit>()
    private val connected = CompletableDeferred<Unit>()
    private val failure = CompletableDeferred<String>()

    suspend fun run(exchange: suspend (String) -> String, onLive: () -> Unit) {
        try {
            withContext(Dispatchers.IO) {
                coroutineScope {
                    launch { error(failure.await()) }
                    val connection = open()
                    withTimeoutOrNull(10_000) { firstFrame.await() }
                        ?: error("The rear camera did not produce a frame. Check Android camera access.")

                    val created = CompletableDeferred<SessionDescription>()
                    connection.createOffer(
                        DescriptionObserver(
                            created = { created.complete(it) },
                            failed = { created.completeExceptionally(IllegalStateException("Could not create the video offer.")) },
                        ),
                        MediaConstraints(),
                    )
                    val offer = withTimeoutOrNull(10_000) { created.await() }
                        ?: error("Creating the video offer timed out.")
                    setDescription(connection, offer, local = true)
                    if (connection.iceGatheringState() == PeerConnection.IceGatheringState.COMPLETE) {
                        gatheringComplete.complete(Unit)
                    }
                    withTimeoutOrNull(10_000) { gatheringComplete.await() }
                        ?: error("Could not gather local video candidates. Check Wi-Fi.")
                    val sdp = connection.localDescription?.description
                    check(sdp != null && "a=candidate:" in sdp) { "No local video address was available. Check Wi-Fi." }
                    val answer = withTimeoutOrNull(20_000) { exchange(sdp) }
                        ?: error("The server did not finish video signaling. Check Wi-Fi and the dashboard server.")
                    setDescription(connection, SessionDescription(SessionDescription.Type.ANSWER, answer), local = false)
                    withTimeoutOrNull(15_000) { connected.await() }
                        ?: error("Live video did not connect. Check that the phone and server share the same Wi-Fi.")
                    withContext(Dispatchers.Main.immediate) { onLive() }
                    awaitCancellation()
                }
            }
        } finally {
            withContext(NonCancellable + Dispatchers.Main.immediate) { preview?.close() }
            withContext(NonCancellable + Dispatchers.IO) { release() }
        }
    }

    private fun open(): PeerConnection {
        initializeWebRtc(context)
        val enumerator = Camera2Enumerator(context)
        val rearCamera = enumerator.deviceNames.firstOrNull { enumerator.isBackFacing(it) }
            ?: error("A rear camera could not be found.")
        val camera = enumerator.createCapturer(rearCamera, object : CameraVideoCapturer.CameraEventsHandler {
            override fun onCameraError(description: String) {
                failure.complete("The rear camera encountered an error. Start a new session to retry.")
            }

            override fun onCameraDisconnected() {
                failure.complete("The rear camera disconnected.")
            }

            override fun onCameraFreezed(description: String) {
                failure.complete("The rear camera stopped sending frames.")
            }

            override fun onCameraOpening(cameraName: String) = Unit
            override fun onFirstFrameAvailable() { firstFrame.complete(Unit) }
            override fun onCameraClosed() = Unit
        }) ?: error("The rear camera could not be opened.")
        capturer = camera

        val contextEgl = EglBase.create().also { egl = it }.eglBaseContext
        val peerFactory = PeerConnectionFactory.builder()
            .setVideoEncoderFactory(DefaultVideoEncoderFactory(contextEgl, false, false))
            .setVideoDecoderFactory(DefaultVideoDecoderFactory(contextEgl))
            .createPeerConnectionFactory()
            .also { factory = it }
        val videoSource = peerFactory.createVideoSource(false).also { source = it }
        val helper = SurfaceTextureHelper.create("WorldLens camera", contextEgl)
            ?: error("Could not prepare the camera video surface.")
        texture = helper
        val downstream = videoSource.capturerObserver
        camera.initialize(helper, context, object : CapturerObserver {
            override fun onCapturerStarted(success: Boolean) = downstream.onCapturerStarted(success)
            override fun onCapturerStopped() = downstream.onCapturerStopped()
            override fun onFrameCaptured(frame: VideoFrame) {
                downstream.onFrameCaptured(frame)
                snapshots.offer(frame)
            }
        })
        val videoTrack = peerFactory.createVideoTrack("worldlens-camera", videoSource).also { track = it }
        preview = LocalCameraPreview(videoTrack, contextEgl)

        val configuration = PeerConnection.RTCConfiguration(emptyList()).apply {
            sdpSemantics = PeerConnection.SdpSemantics.UNIFIED_PLAN
        }
        val connection = peerFactory.createPeerConnection(configuration, observer)
            ?: error("Could not initialize the video connection.")
        peer = connection
        checkNotNull(
            connection.addTransceiver(
                videoTrack,
                RtpTransceiver.RtpTransceiverInit(RtpTransceiver.RtpTransceiverDirection.SEND_ONLY),
            ),
        ) { "Could not attach the camera to the stream." }
        camera.startCapture(640, 480, 15)
        return connection
    }

    private val observer = object : PeerConnection.Observer {
        override fun onConnectionChange(state: PeerConnection.PeerConnectionState) {
            when (state) {
                PeerConnection.PeerConnectionState.CONNECTED -> connected.complete(Unit)
                PeerConnection.PeerConnectionState.DISCONNECTED,
                PeerConnection.PeerConnectionState.FAILED,
                PeerConnection.PeerConnectionState.CLOSED -> failure.complete("The live video connection ended.")
                else -> Unit
            }
        }

        override fun onIceGatheringChange(state: PeerConnection.IceGatheringState) {
            if (state == PeerConnection.IceGatheringState.COMPLETE) gatheringComplete.complete(Unit)
        }

        override fun onSignalingChange(state: PeerConnection.SignalingState) = Unit
        override fun onIceConnectionChange(state: PeerConnection.IceConnectionState) = Unit
        override fun onIceConnectionReceivingChange(receiving: Boolean) = Unit
        override fun onIceCandidate(candidate: IceCandidate) = Unit
        override fun onIceCandidatesRemoved(candidates: Array<out IceCandidate>) = Unit
        override fun onAddStream(stream: MediaStream) = Unit
        override fun onRemoveStream(stream: MediaStream) = Unit
        override fun onDataChannel(channel: DataChannel) = Unit
        override fun onRenegotiationNeeded() = Unit
    }

    private suspend fun setDescription(connection: PeerConnection, sdp: SessionDescription, local: Boolean) {
        val result = CompletableDeferred<Unit>()
        val callback = DescriptionObserver(
            applied = { result.complete(Unit) },
            failed = { result.completeExceptionally(IllegalStateException("Could not apply the video session description.")) },
        )
        if (local) connection.setLocalDescription(callback, sdp) else connection.setRemoteDescription(callback, sdp)
        withTimeoutOrNull(10_000) { result.await() } ?: error("Setting up the video session timed out.")
    }

    private fun release() {
        snapshots.close()
        capturer?.let { camera ->
            runCatching { camera.stopCapture() }
            runCatching { camera.dispose() }
        }
        runCatching { peer?.dispose() }
        runCatching { track?.dispose() }
        runCatching { source?.dispose() }
        runCatching { texture?.dispose() }
        runCatching { factory?.dispose() }
        runCatching { egl?.release() }
    }

    private class DescriptionObserver(
        private val created: (SessionDescription) -> Unit = {},
        private val applied: () -> Unit = {},
        private val failed: () -> Unit,
    ) : SdpObserver {
        override fun onCreateSuccess(sdp: SessionDescription) = created(sdp)
        override fun onSetSuccess() = applied()
        override fun onCreateFailure(message: String) = failed()
        override fun onSetFailure(message: String) = failed()
    }

    private companion object {
        private var initialized = false

        @Synchronized
        fun initializeWebRtc(context: Context) {
            if (!initialized) {
                PeerConnectionFactory.initialize(PeerConnectionFactory.InitializationOptions.builder(context).createInitializationOptions())
                initialized = true
            }
        }
    }
}
