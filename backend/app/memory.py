"""Session-scoped retrieval with explicit OCR provenance and ambiguity handling."""

import re
import unicodedata
from datetime import timedelta

import numpy as np
from sqlalchemy import select

from .answer_policy import question_intent
from .arabic_text import ARABIC_SCORE, OCR_REVISION, TRANSLATION_REVISION, has_arabic, translation_is_usable
from .consent import LIFECYCLE_LOCK, require_allowed
from .models import Analysis, utcnow
from .repository import serialize

# Heuristics, not calibrated confidence values. Preserve the existing CLIP cutoff.
MIN_SIMILARITY = 0.18
AMBIGUITY_MARGIN = 0.03
STOP_WORDS = set('the a an what was is it i did just in of to where when do does can could you see saw '
                 'this that there please me my at on and for about tell read describe find '
                 'le la les de du des un une que est je ou quand quel quelle quels quelles '
                 'ce cette ces dans sur et pour moi mon ma mes il elle sont ai vu voir lis decris trouve'.split())

# Reading requests name their subject, not a scene that merely resembles text.
# These are request/context words, never names such as pharmacy or timetable.
READ_CONTEXT_WORDS = set('say says said mean means meaning sign signs label labels notice notices '
                         'word words written writing text read translate translation show shows shown '
                         'recorded image images photo photos picture pictures passed earlier recent '
                         'last previous previously saved old before ago '
                         'panneau panneaux etiquette etiquettes avis mot mots texte ecrit ecrits dit disait signifie '
                         'signification traduction traduit cette cet l d dernier derniere precedent precedente '
                         'ancien ancienne enregistre enregistree avant auparavant tout heure'.split())


def reading_subjects(question, translated):
    if question_intent(question, translated or question).kind not in ('read', 'value'):
        return []
    return [subject for query in (question, translated or '')
            if (subject := tokens(query) - READ_CONTEXT_WORDS)]


def tokens(value):
    text = unicodedata.normalize('NFKD', str(value).casefold())
    text = ''.join(char for char in text if not unicodedata.combining(char))
    return set(re.findall(r'\w+', text)) - STOP_WORDS


def _texts(row):
    result = row.get('result') or {}
    detected = ' '.join(str(item.get(field, '')) for item in result.get('objects', [])
                        if item.get('source') == 'yolox' for field in ('label', 'source_label', 'detail'))
    evidence = result.get('ocr_evidence', [])
    ocr = ' '.join(r.get('text', '') for r in evidence
                   if not (has_arabic(r.get('text', '')) and any(c.isdecimal() for c in r.get('text', '')))) if evidence else ' '.join(str(value) for value in result.get('readable_text', []))
    # A requested Find target or a cautious miss is not evidence it was seen.
    if result.get('scan_options', {}).get('mode') == 'find' and result.get('find_result', {}).get('status') != 'found':
        return ocr, detected
    if not result:
        return ocr, row.get('search_text') or ''  # Legacy fallback, never treated as OCR.
    parts = [result.get('description', '')]
    for group, fields in [('objects', ('label', 'detail')), ('signs', ('text', 'meaning')),
                          ('findings', ('label', 'detail', 'evidence'))]:
        for item in result.get(group, []):
            parts.extend(str(item.get(field, '')) for field in fields)
    return ocr, ' '.join(parts) + ' ' + detected


def _cosine(a, b):
    if a is None or b is None:
        return None
    try:
        a, b = np.asarray(a, dtype=np.float32), np.asarray(b, dtype=np.float32)
        if a.ndim != 1 or not a.size or a.shape != b.shape or not np.isfinite(a).all() or not np.isfinite(b).all():
            return None
        norm = float(np.linalg.norm(a) * np.linalg.norm(b))
        return float(np.dot(a, b) / norm) if np.isfinite(norm) and norm > 1e-8 else None
    except (ValueError, TypeError, OverflowError):
        return None


def rank_candidates(rows, question, vector=None, model=None, alternate_query=None, limit=3):
    queries = [value for value in [tokens(question), tokens(alternate_query or '')] if value]
    subjects = reading_subjects(question, alternate_query)
    ranked = []
    for row in rows:
        ocr, caption = _texts(row)
        ocr_words, caption_words = tokens(ocr), tokens(caption)
        result = row.get('result') or {}
        source_texts = {r.get('text') for r in result.get('ocr_evidence', [])
                        if r.get('engine') == 'rapidocr-arabic' and r.get('model_revision') == OCR_REVISION
                        and r.get('score', 0) >= ARABIC_SCORE
                        and not any(c.isdecimal() for c in r.get('text', ''))}
        meanings = []
        for entry in result.get('text_translations', []):
            if (entry.get('source_text') in source_texts and entry.get('model_revision') == TRANSLATION_REVISION
                    and translation_is_usable(entry['source_text'], entry.get('english', ''))):
                meanings.append(entry['english'])
                if translation_is_usable(entry['source_text'], entry.get('text', ''), entry.get('language', 'en')):
                    meanings.append(entry['text'])
        translated_words = tokens(' '.join(meanings))
        # CLIP similarity alone cannot establish that a photographed sign is the
        # requested timetable. Generic words such as 'sign' must not qualify it.
        supported = ocr_words | caption_words | translated_words
        if subjects and not any(subject <= supported for subject in subjects):
            continue
        translated_overlap = max((len(query & translated_words) / len(query) for query in queries), default=0)
        ocr_overlap = max((len(query & ocr_words) / len(query) for query in queries), default=0)
        caption_overlap = max((len(query & caption_words) / len(query) for query in queries), default=0)
        overlap = max(ocr_overlap, caption_overlap, translated_overlap)
        similarity = _cosine(vector, row.get('embedding')) if row.get('embedding_model') == model else None
        if overlap == 0 and (similarity is None or similarity < MIN_SIMILARITY):
            continue
        score = (similarity or 0) + 0.35 * overlap
        value = {key: item for key, item in row.items() if key not in ('embedding', 'embedding_model', 'search_text', 'image_sha256')}
        value['retrieval'] = {'score': round(score, 4), 'clip_similarity': similarity,
                              'text_overlap': overlap, 'ocr_overlap': ocr_overlap, 'caption_overlap': caption_overlap,
                              'translated_overlap': translated_overlap}
        ranked.append((value, row.get('image_sha256')))
    ranked.sort(key=lambda pair: (pair[0]['retrieval']['score'], pair[0]['retrieval']['ocr_overlap'],
                                  pair[0]['captured_at'], pair[0]['id']), reverse=True)
    selected, hashes = [], set()
    for value, checksum in ranked:
        if checksum and checksum in hashes:
            continue
        selected.append(value)
        if checksum:
            hashes.add(checksum)
        if len(selected) == limit:
            break
    return selected


def needs_selection(candidates):
    return len(candidates) > 1 and candidates[0]['retrieval']['score'] - candidates[1]['retrieval']['score'] <= AMBIGUITY_MARGIN


def retrieve(factory, session_id, question, vector=None, model=None, seconds=300, limit=3, alternate_query=None):
    now = utcnow()
    with LIFECYCLE_LOCK, factory() as db:
        require_allowed(db, session_id)
        rows = db.scalars(select(Analysis).where(
            Analysis.session_id == str(session_id), Analysis.status == 'completed',
            Analysis.privacy_state == 'redacted', Analysis.expires_at > now,
            Analysis.captured_at >= now - timedelta(seconds=seconds), Analysis.captured_at <= now,
        ).order_by(Analysis.captured_at.desc()).limit(5000))
        values = [serialize(row) | {'embedding': row.embedding, 'embedding_model': row.embedding_model,
                                   'search_text': row.search_text, 'image_sha256': row.image_sha256} for row in rows]
    return rank_candidates(values, question, vector, model, alternate_query, limit)
