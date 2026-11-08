"""Local, fixed-vocabulary YOLOX inference on face-covered images.

Preprocessing/decoding follow OpenCV Zoo's Apache-2.0 YOLOX model export.
Scores are model scores, not calibrated probabilities. No identity recognition.
"""

import hashlib
import re
import unicodedata

import numpy as np

MODEL_FILE = 'object_detection_yolox_2022nov.onnx'
MODEL_SHA256 = 'c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063'
MODEL_REVISION = 'yolox-s-' + MODEL_SHA256[:12]
CLASSES = (
    'person', 'bicycle', 'car', 'motorcycle', 'airplane', 'bus', 'train', 'truck', 'boat',
    'traffic light', 'fire hydrant', 'stop sign', 'parking meter', 'bench', 'bird', 'cat', 'dog',
    'horse', 'sheep', 'cow', 'elephant', 'bear', 'zebra', 'giraffe', 'backpack', 'umbrella',
    'handbag', 'tie', 'suitcase', 'frisbee', 'skis', 'snowboard', 'sports ball', 'kite',
    'baseball bat', 'baseball glove', 'skateboard', 'surfboard', 'tennis racket', 'bottle',
    'wine glass', 'cup', 'fork', 'knife', 'spoon', 'bowl', 'banana', 'apple', 'sandwich', 'orange',
    'broccoli', 'carrot', 'hot dog', 'pizza', 'donut', 'cake', 'chair', 'couch', 'potted plant',
    'bed', 'dining table', 'toilet', 'tv', 'laptop', 'mouse', 'remote', 'keyboard', 'cell phone',
    'microwave', 'oven', 'toaster', 'sink', 'refrigerator', 'book', 'clock', 'vase', 'scissors',
    'teddy bear', 'hair drier', 'toothbrush',
)
FRENCH = (
    'personne', 'vélo', 'voiture', 'moto', 'avion', 'bus', 'train', 'camion', 'bateau',
    'feu de circulation', 'borne incendie', 'panneau stop', 'parcmètre', 'banc', 'oiseau', 'chat',
    'chien', 'cheval', 'mouton', 'vache', 'éléphant', 'ours', 'zèbre', 'girafe', 'sac à dos',
    'parapluie', 'sac à main', 'cravate', 'valise', 'frisbee', 'skis', 'snowboard', 'ballon',
    'cerf-volant', 'batte de baseball', 'gant de baseball', 'skateboard', 'planche de surf',
    'raquette de tennis', 'bouteille', 'verre à vin', 'tasse', 'fourchette', 'couteau', 'cuillère',
    'bol', 'banane', 'pomme', 'sandwich', 'orange', 'brocoli', 'carotte', 'hot-dog', 'pizza',
    'beignet', 'gâteau', 'chaise', 'canapé', 'plante en pot', 'lit', 'table à manger', 'toilettes',
    'télévision', 'ordinateur portable', 'souris', 'télécommande', 'clavier', 'téléphone portable',
    'micro-ondes', 'four', 'grille-pain', 'évier', 'réfrigérateur', 'livre', 'horloge', 'vase',
    'ciseaux', 'ours en peluche', 'sèche-cheveux', 'brosse à dents',
)
POSITIONS = {'en': {'left': 'on the left', 'center': 'near the center', 'right': 'on the right'},
             'fr': {'left': 'à gauche', 'center': 'au centre', 'right': 'à droite'}}


def position(box):
    center = (box[0] + box[2]) / 2
    return 'left' if center < 0.4 else 'right' if center > 0.6 else 'center'


def normalized_target(value):
    value = ''.join(c for c in unicodedata.normalize('NFKD', value.casefold())
                    if not unicodedata.combining(c))
    return re.sub(r'^(?:a|an|the|my|un|une|le|la|les|mon|ma)\s+', '', value.strip())


def target_class(value):
    value = normalized_target(value)
    aliases = {'bike': 'bicycle', 'motorbike': 'motorcycle', 'sofa': 'couch',
               'mobile phone': 'cell phone', 'phone': 'cell phone', 'table': 'dining table',
               'television': 'tv', 'computer mouse': 'mouse'}
    for english, french in zip(CLASSES, FRENCH):
        if value in (english, normalized_target(french)):
            return english
    # Adjectives and unsupported nouns are not silently dropped: a blue cup
    # cannot satisfy a request for a red cup, and a stop sign is not any sign.
    return aliases.get(value)


def question_target(question):
    folded = ''.join(c for c in unicodedata.normalize('NFKD', question.casefold()) if not unicodedata.combining(c))
    match = re.fullmatch(r'(?:where\s+(?:is|are)|find|locate|can you see|ou est|ou sont|trouvez?|localisez?|vois-tu)\s+(.+?)[?.!]*',
                         folded.strip())
    return target_class(match[1].rstrip('?.!')) if match else None


def find_summary(objects, label, language):
    matches = [row for row in objects if row['source_label'] == label and row['score'] >= 0.60]
    if not matches:
        return None
    match = max(matches, key=lambda row: row['score'])
    where = POSITIONS[language][match['position']]
    message = (f'A possible {label} is visible {where}.' if language == 'en'
               else f"Un objet possible de type {localized_label(label, 'fr')} est visible {where}.")
    return {'status': 'found', 'detail': message, 'positions': [match['position']],
            'evidence_source': 'detector'}


def localized_label(label, language):
    return FRENCH[CLASSES.index(label)] if language == 'fr' else label


class ObjectDetector:
    def __init__(self, model_cache):
        import cv2

        path = model_cache / MODEL_FILE
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != MODEL_SHA256:
            raise ValueError('Object model missing or changed. Run scripts/download_models.py --only objects.')
        self.net = cv2.dnn.readNetFromONNX(str(path))
        self.net.setPreferableBackend(cv2.dnn.DNN_BACKEND_OPENCV)
        self.net.setPreferableTarget(cv2.dnn.DNN_TARGET_CPU)
        grids, strides = [], []
        for stride in (8, 16, 32):
            y, x = np.mgrid[:640 // stride, :640 // stride]
            grids.append(np.stack((x, y), axis=-1).reshape(-1, 2))
            strides.append(np.full((x.size, 1), stride))
        self.grid, self.strides = np.concatenate(grids), np.concatenate(strides)

    def detect(self, image):
        import cv2

        rgb = np.asarray(image.convert('RGB'))
        height, width = rgb.shape[:2]
        scale = min(640 / width, 640 / height)
        resized = cv2.resize(rgb, (int(width * scale), int(height * scale)))
        padded = np.full((640, 640, 3), 114, dtype=np.float32)
        padded[:resized.shape[0], :resized.shape[1]] = resized
        self.net.setInput(np.ascontiguousarray(padded.transpose(2, 0, 1)[None]))
        return self.decode(self.net.forward(), width, height, scale)

    def decode(self, output, width, height, scale, threshold=0.5):
        output = np.asarray(output)
        if output.shape != (1, 8400, 85) or not np.isfinite(output).all():
            raise ValueError('Invalid object detector output.')
        scores = output[0, :, 4:5] * output[0, :, 5:]
        labels = scores.argmax(axis=1)
        best = scores[np.arange(len(scores)), labels]
        indices = np.flatnonzero((best >= threshold) & (best <= 1))
        indices = indices[np.argsort(-best[indices], kind='stable')[:1000]]
        raw = output[0, indices, :4]
        centers = (raw[:, :2] + self.grid[indices]) * self.strides[indices]
        sizes = np.exp(np.clip(raw[:, 2:4], -16, 16)) * self.strides[indices]
        boxes = np.concatenate((centers - sizes / 2, centers + sizes / 2), axis=1) / scale
        boxes /= [width, height, width, height]
        boxes = boxes.clip(0, 1)
        kept = []
        for i, index in enumerate(indices):
            box = boxes[i]
            if box[2] <= box[0] or box[3] <= box[1] or np.prod(box[2:] - box[:2]) < 0.0001:
                continue
            duplicate = False
            for previous in kept:
                if previous['class_id'] != int(labels[index]):
                    continue
                other = np.asarray(previous['box'])
                intersection = np.prod(np.maximum(0, np.minimum(box[2:], other[2:]) - np.maximum(box[:2], other[:2])))
                union = np.prod(box[2:] - box[:2]) + np.prod(other[2:] - other[:2]) - intersection
                if intersection / max(union, 1e-12) > 0.45:
                    duplicate = True
                    break
            if duplicate:
                continue
            kept.append({'class_id': int(labels[index]), 'label': CLASSES[labels[index]],
                         'score': float(best[index]), 'box': [float(v) for v in box],
                         'position': position(box)})
            if len(kept) == 30:
                break
        return kept


def observations(detections, language):
    return [{'label': localized_label(row['label'], language), 'source_label': row['label'],
             'position': row['position'], 'detail': 'Possible object detection.' if language == 'en'
             else 'Détection possible d’un objet.', 'source': 'yolox', 'box': row['box'],
             'score': row['score'], 'model_revision': MODEL_REVISION} for row in detections]


def evidence_summary(objects, evidence, width, height, language='en'):
    """Spatial text evidence does not assert a physical sign, door or brand."""
    unique = list(dict.fromkeys((row['source_label'], row['position']) for row in objects if row.get('source') == 'yolox'))[:3]
    if unique:
        items = [localized_label(label, language) + ' ' + POSITIONS[language][where] for label, where in unique]
        return ('Possible objects are visible: ' if language == 'en' else 'Des objets possibles sont visibles : ') + '; '.join(items) + '.'
    if evidence:
        # Do not use recognized words, scores or a requested target as object evidence.
        points = np.asarray(evidence[0].box, dtype=float)
        if points.shape == (4, 2) and np.isfinite(points).all() and width > 0 and height > 0:
            box = [points[:, 0].min() / width, points[:, 1].min() / height,
                   points[:, 0].max() / width, points[:, 1].max() / height]
            if 0 <= box[0] < box[2] <= 1 and 0 <= box[1] < box[3] <= 1:
                where = POSITIONS[language][position(box)]
                return (f'There appears to be text {where}; I cannot confirm the surrounding objects.' if language == 'en'
                        else f'Une zone de texte semble visible {where} ; je ne peux pas confirmer les objets autour.')
    return None
