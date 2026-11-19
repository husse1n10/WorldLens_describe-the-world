package org.aidescribesworld.ai_describes_world;

import android.app.Activity;
import android.content.Context;
import android.graphics.ImageFormat;
import android.graphics.Rect;
import android.graphics.YuvImage;
import android.hardware.camera2.CameraCharacteristics;
import android.hardware.camera2.CameraManager;
import android.media.Image;
import android.os.Build;
import android.os.SystemClock;

import com.google.ar.core.ArCoreApk;
import com.google.ar.core.Config;
import com.google.ar.core.Coordinates2d;
import com.google.ar.core.Frame;
import com.google.ar.core.Session;
import com.google.ar.core.TrackingState;
import com.google.ar.core.exceptions.NotYetAvailableException;
import io.flutter.plugin.common.MethodChannel;

import java.io.ByteArrayOutputStream;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.atomic.AtomicBoolean;

/** One stationary measurement. All camera and depth resources belong to this session. */
final class DepthCapture {
    private static final int SIDE = 48;
    private final Activity activity;
    private volatile AtomicBoolean active;

    DepthCapture(Activity activity) { this.activity = activity; }

    void cancel() {
        AtomicBoolean running = active;
        if (running != null) running.set(false);
    }

    void start(MethodChannel.Result result) {
        if (active != null || Build.VERSION.SDK_INT < 27) {
            result.error("unavailable", "Depth is unavailable. You can still use Find an object.", null);
            return;
        }
        final AtomicBoolean running = new AtomicBoolean(true);
        active = running;
        ArCoreApk.getInstance().checkAvailabilityAsync(activity, availability ->
                activity.runOnUiThread(() -> {
                    if (!running.get() || availability != ArCoreApk.Availability.SUPPORTED_INSTALLED) {
                        active = null;
                        String message = "Depth is unavailable. You can still use Find an object.";
                        if (availability == ArCoreApk.Availability.SUPPORTED_NOT_INSTALLED ||
                                availability == ArCoreApk.Availability.SUPPORTED_APK_TOO_OLD) {
                            message = "Install or update Google Play Services for AR, then try again.";
                        }
                        result.error("unavailable", running.get() ? message : "Measurement stopped.", null);
                        return;
                    }
                    capture(running, result);
                }));
    }

    private void capture(AtomicBoolean running, MethodChannel.Result result) {
        final int rotation = activity.getWindowManager().getDefaultDisplay().getRotation() * 90;
        new Thread(() -> {
            List<Map<String,Object>> frames = new ArrayList<>();
            long capturedAt = 0;
            Session session = null;
            boolean resumed = false;
            try {
                session = new Session(activity.getApplicationContext());
                if (!session.isDepthModeSupported(Config.DepthMode.RAW_DEPTH_ONLY)) {
                    throw new IllegalStateException("Depth unavailable");
                }
                Config config = session.getConfig();
                config.setDepthMode(Config.DepthMode.RAW_DEPTH_ONLY);
                config.setTextureUpdateMode(Config.TextureUpdateMode.EXPOSE_HARDWARE_BUFFER);
                session.configure(config);
                CameraManager manager = (CameraManager) activity.getSystemService(Context.CAMERA_SERVICE);
                Integer sensor = manager.getCameraCharacteristics(session.getCameraConfig().getCameraId())
                        .get(CameraCharacteristics.SENSOR_ORIENTATION);
                if (sensor == null) throw new IllegalStateException("Unknown camera orientation");
                int clockwise = (sensor - rotation + 360) % 360;
                session.setDisplayGeometry(rotation / 90, 640, 480);
                if (!running.get()) throw new IllegalStateException("Cancelled");
                session.resume();
                resumed = true;
                long deadline = SystemClock.elapsedRealtime() + 12000;
                long previous = 0;
                while (running.get() && frames.size() < 3 && SystemClock.elapsedRealtime() < deadline) {
                    Frame frame = session.update();
                    long timestamp = frame.getTimestamp();
                    if (frame.getCamera().getTrackingState() != TrackingState.TRACKING ||
                            timestamp - previous < 150_000_000L) continue;
                    try (Image depth = frame.acquireRawDepthImage16Bits();
                         Image confidence = frame.acquireRawDepthConfidenceImage();
                         Image rgb = frame.acquireCameraImage()) {
                        if (timestamp != depth.getTimestamp() || timestamp != rgb.getTimestamp() ||
                                timestamp != confidence.getTimestamp()) continue;
                        // Discard an earlier sample if fresh depth stopped arriving.
                        if (timestamp - previous > 1_000_000_000L) frames.clear();
                        int[] ranges = alignedRanges(frame, rgb, depth, confidence, clockwise);
                        int valid = 0;
                        for (int r : ranges) if (r > 0) valid++;
                        if (valid < 12) continue;
                        Map<String,Object> sample = new HashMap<>();
                        sample.put("jpeg", jpeg(rgb));
                        sample.put("rotation", clockwise);
                        sample.put("side", SIDE);
                        sample.put("ranges", ranges);
                        frames.add(sample);
                        capturedAt = SystemClock.elapsedRealtime();
                        previous = timestamp;
                    } catch (NotYetAvailableException ignored) {
                        // ARCore can track before depth becomes available.
                    }
                }
            } catch (Exception | LinkageError ignored) {
                frames.clear();
            } finally {
                if (session != null) {
                    try {
                        if (resumed) session.pause();
                    } catch (RuntimeException closing) {
                        frames.clear();
                    }
                    try {
                        session.close();
                    } catch (RuntimeException closing) {
                        frames.clear();
                    }
                }
                final long snapshotTime = capturedAt;
                activity.runOnUiThread(() -> {
                    active = null;
                    if (running.get() && frames.size() == 3) {
                        Map<String,Object> packet = new HashMap<>();
                        packet.put("samples", frames);
                        packet.put("ageMs", SystemClock.elapsedRealtime() - snapshotTime);
                        result.success(packet);
                    } else {
                        result.error("unavailable", "No reliable depth reading. Try in better light or use direction only.", null);
                    }
                });
            }
        }, "WorldLens depth").start();
    }

    // Map an upright grid into the CPU image, then use ARCore's crop mapping
    // to locate the corresponding raw depth and confidence pixels.
    private static int[] alignedRanges(Frame frame, Image rgb, Image depth, Image conf, int rotation) {
        int count = SIDE * SIDE;
        float[] pixels = new float[count * 2], uv = new float[count * 2];
        for (int i = 0; i < count; i++) {
            float x = ((i % SIDE) + .5f) / SIDE, y = ((i / SIDE) + .5f) / SIDE;
            float sx = x, sy = y;
            if (rotation == 90) { sx = y; sy = 1 - x; }
            if (rotation == 180) { sx = 1 - x; sy = 1 - y; }
            if (rotation == 270) { sx = 1 - y; sy = x; }
            pixels[2*i] = sx * rgb.getWidth();
            pixels[2*i+1] = sy * rgb.getHeight();
        }
        frame.transformCoordinates2d(Coordinates2d.IMAGE_PIXELS, pixels, Coordinates2d.TEXTURE_NORMALIZED, uv);
        Image.Plane dp = depth.getPlanes()[0], cp = conf.getPlanes()[0];
        ByteBuffer depths = dp.getBuffer().order(ByteOrder.LITTLE_ENDIAN), scores = cp.getBuffer();
        float[] focal = frame.getCamera().getImageIntrinsics().getFocalLength();
        float[] principal = frame.getCamera().getImageIntrinsics().getPrincipalPoint();
        int[] ranges = new int[count];
        for (int i = 0; i < count; i++) {
            float u = uv[2*i], v = uv[2*i+1];
            if (!(u >= 0 && u < 1 && v >= 0 && v < 1)) continue;
            int x = (int)(u * depth.getWidth()), y = (int)(v * depth.getHeight());
            if ((scores.get(cp.getRowStride()*y + cp.getPixelStride()*x) & 255) < 192) continue;
            int z = depths.getShort(dp.getRowStride()*y + dp.getPixelStride()*x) & 65535;
            if (z < 350 || z > 5500) continue;
            double dx = (pixels[2*i] - principal[0])/focal[0], dy = (pixels[2*i+1] - principal[1])/focal[1];
            ranges[i] = (int)Math.round(z * Math.sqrt(1 + dx*dx + dy*dy));
        }
        return ranges;
    }

    private static byte[] jpeg(Image image) {
        int width = image.getWidth(), height = image.getHeight();
        byte[] nv21 = new byte[width*height*3/2];
        for (int p = 0; p < 3; p++) {
            Image.Plane plane = image.getPlanes()[p];
            ByteBuffer buffer = plane.getBuffer();
            int w = p == 0 ? width : width/2, h = p == 0 ? height : height/2;
            for (int y = 0; y < h; y++) {
                for (int x = 0; x < w; x++) {
                    int dest = p == 0 ? y*w+x : width*height + 2*(y*w+x) + (p == 1 ? 1 : 0);
                    nv21[dest] = buffer.get(y*plane.getRowStride() + x*plane.getPixelStride());
                }
            }
        }
        ByteArrayOutputStream bytes = new ByteArrayOutputStream();
        if (!new YuvImage(nv21, ImageFormat.NV21, width, height, null)
                .compressToJpeg(new Rect(0, 0, width, height), 82, bytes)) throw new IllegalStateException("Camera image unavailable");
        return bytes.toByteArray();
    }
}
