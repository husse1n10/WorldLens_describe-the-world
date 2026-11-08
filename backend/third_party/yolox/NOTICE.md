# YOLOX model notice

The optional object detector is OpenCV Zoo's YOLOX-S COCO export, published under
the Apache License 2.0. The upstream license is included in this directory.

- Model and reference preprocessing/decoding: https://github.com/opencv/opencv_zoo/tree/main/models/object_detection_yolox
- Upstream training project: https://github.com/Megvii-BaseDetection/YOLOX
- Pinned publisher mirror: https://huggingface.co/opencv/opencv_zoo/tree/d4938dfc9d4ec5d098bfa33e98b3f3345a236586/models/object_detection_yolox
- Weight file SHA-256: c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063

WorldLens uses its own bounded image processing, coordinate conversion,
class-aware suppression and observation metadata. No training or fine-tuning is
performed. The detector covers 80 COCO classes, including stop signs, but does
not cover generic signs, doors or arbitrary user-described objects. Model scores
are not calibrated probabilities, and missed detections do not establish absence.
