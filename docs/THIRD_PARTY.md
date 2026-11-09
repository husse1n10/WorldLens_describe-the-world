# Third-party components and references

The project uses open-source application libraries; hosting and development SDKs have separate service/distribution terms. Open-source does not guarantee free hosted inference. No project-wide license is assigned on your behalf; choose one before public distribution and preserve third-party notices.

| Component | Reference |
|---|---|
| Flutter/Dart | https://github.com/flutter/flutter/blob/master/LICENSE |
| FastAPI | https://github.com/fastapi/fastapi/blob/master/LICENSE |
| SQLAlchemy | https://github.com/sqlalchemy/sqlalchemy/blob/main/LICENSE |
| MySQL Community | https://www.mysql.com/about/legal/licensing/ |
| MySQL Connector/Python | https://github.com/mysql/mysql-connector-python — review GPL/exception terms before redistribution |
| HTTPX | https://github.com/encode/httpx/blob/master/LICENSE.md |
| Pillow | https://github.com/python-pillow/Pillow/blob/main/LICENSE |
| Flutter packages | Exact versions in `mobile/pubspec.lock`; licenses at https://pub.dev |
| v0.4 image descriptions | https://huggingface.co/HuggingFaceTB/SmolVLM-500M-Instruct |
| v0.4 image/text retrieval | https://huggingface.co/openai/clip-vit-base-patch32 |
| v0.4 face detection | https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet |
| v0.4 OCR | https://github.com/RapidAI/RapidOCR |
| v0.4 translation | https://huggingface.co/Helsinki-NLP/opus-mt-en-fr and https://huggingface.co/Helsinki-NLP/opus-mt-fr-en |
| v0.4 WebRTC | https://github.com/aiortc/aiortc and https://pub.dev/packages/flutter_webrtc |
| v0.4 speech recognition | https://github.com/SYSTRAN/faster-whisper and https://huggingface.co/Systran/faster-whisper-base |
| v0.4 spoken output | Device/browser voices; https://pub.dev/packages/flutter_tts |
| v0.8.2 object detection | OpenCV Zoo YOLOX-S, Apache 2.0; pinned hash in backend/model-revisions.json; license/notice in backend/third_party/yolox |

The normal source release excludes model weights, SDKs, Java, MySQL binaries and Python environments. The optional v0.8.2 offline update bundles the single Apache-2.0 YOLOX model with its license; other models remain in the existing installation. Review exact deployed model licenses and provider privacy/retention terms before uploading personal images.

Primary setup/design references checked during this project:

- https://docs.flutter.dev/platform-integration/android/setup
- https://docs.flutter.dev/install/manual
- https://docs.flutter.dev/ui/accessibility/accessibility-testing
- https://dev.mysql.com/doc/refman/8.4/en/windows-installation.html
- https://dev.mysql.com/doc/refman/8.4/en/innodb-locking-reads.html
- https://fastapi.tiangolo.com/deployment/concepts/
- https://huggingface.co/docs/inference-providers/tasks/image-text-to-text
- https://www.python.org/downloads/windows/
- https://developer.android.com/studio
- https://git-scm.com/install/windows
- https://osv.dev and https://github.com/pypa/pip-audit

These sources support technology/setup choices, not real-model accuracy or production safety.
