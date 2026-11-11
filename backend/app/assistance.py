"""Deterministic presentation of model observations; no route or crossing decisions."""

import hashlib
import re
import unicodedata

from .answer_policy import uncertain_detection, words
from .schemas import ScanOptions

LANGUAGES = {"en": "English", "ar": "Arabic", "fr": "French"}
COPY = {
    "en": {
        "recorded": "Recorded image. Directions are relative to the camera.",
        "uncertain": "Possible observation: ",
        "position": {"left": "left", "center": "center", "right": "right", "unknown": "position unclear"},
        "state": {
            "unknown": "unclear",
            "open": "open",
            "closed": "closed",
            "partly_open": "partly open",
            "ascending": "going up",
            "descending": "going down",
            "red": "red",
            "amber": "amber",
            "green": "green",
            "walk": "walking-person symbol",
            "dont_walk": "stop-hand symbol",
        },
        "door": "Door appears {state}, {position}.",
        "handle": "Handle: {position}.",
        "signal": "{kind} signal appears to show {state}, {position}. This is not a crossing instruction.",
        "signal_type": {"pedestrian": "Pedestrian", "vehicle": "Vehicle", "unknown": "Unclassified"},
        "restriction": "Restriction sign visible: {text}. This image cannot confirm whether you crossed it.",
        "quality": {
            "dark": "The image appears too dark. Try another capture with more light if available.",
            "blurred": "The image appears blurred. Hold the phone steady for the next capture.",
            "glare": "Glare obscures part of the image. Try adjusting the camera angle while stationary.",
            "obstructed": "The camera view appears partly covered. Check the lens.",
            "poor_framing": "The subject is partly outside the image. Reframe the camera while stationary.",
        },
        "find": {
            "found": "Possible match for {target}: {detail}",
            "not_seen": "{target} was not identified in this image. It may be partly hidden or outside the camera view. A missed detection does not prove absence.",
            "uncertain": "I cannot reliably identify {target} in this image. It may be partly hidden or outside the camera view. Try another angle while stationary.",
        },
        "no_text": "No readable text was returned for this image.",
        "no_new": "No new observation announcements. This does not mean the surroundings are clear.",
        "crossing": "I can describe a recorded signal, but cannot determine when it is safe to cross.",
        "demo": "DEMO: The uploaded image was not analyzed. Enable local AI to describe it.",
        "demo_limit": "Synthetic response for testing the app and database only.",
        "demo_answer": "DEMO: No AI inspected this image. Enable local AI for image-grounded answers.",
    },
    "ar": {
        "recorded": "صورة مسجلة. الاتجاهات بالنسبة إلى الكاميرا.",
        "uncertain": "ملاحظة محتملة: ",
        "position": {
            "left": "على اليسار",
            "center": "في الوسط",
            "right": "على اليمين",
            "unknown": "الموقع غير واضح",
        },
        "state": {
            "unknown": "غير واضح",
            "open": "مفتوح",
            "closed": "مغلق",
            "partly_open": "مفتوح جزئياً",
            "ascending": "صاعد",
            "descending": "نازل",
            "red": "أحمر",
            "amber": "أصفر",
            "green": "أخضر",
            "walk": "رمز شخص يمشي",
            "dont_walk": "رمز يد للتوقف",
        },
        "door": "يبدو الباب {state}، {position}.",
        "handle": "المقبض: {position}.",
        "signal": "إشارة {kind} تبدو {state}، {position}. هذا وصف وليس أمراً بالعبور.",
        "signal_type": {"pedestrian": "المشاة", "vehicle": "المركبات", "unknown": "غير مصنفة"},
        "restriction": "لافتة تقييد ظاهرة: {text}. لا يمكن تحديد إن تم تجاوز الحدود.",
        "quality": {
            "dark": "تبدو الصورة مظلمة جداً. التقط صورة أخرى بإضاءة أفضل إن أمكن.",
            "blurred": "تبدو الصورة ضبابية. ثبّت الهاتف عند التصوير مجدداً.",
            "glare": "الوهج يحجب جزءاً من الصورة. عدّل زاوية الكاميرا وأنت ثابت.",
            "obstructed": "يبدو أن الكاميرا مغطاة جزئياً. تحقّق من العدسة.",
            "poor_framing": "جزء من الهدف خارج الصورة. عدّل اتجاه الكاميرا وأنت ثابت.",
        },
        "find": {
            "found": "تطابق محتمل مع {target}: {detail}",
            "not_seen": "لم يتم التعرف على {target} في هذه الصورة. قد يكون محجوباً جزئياً أو خارج مجال الكاميرا. هذا لا يثبت غيابه.",
            "uncertain": "لا أستطيع تحديد {target} بموثوقية في هذه الصورة. قد يكون محجوباً جزئياً أو خارج مجال الكاميرا.",
        },
        "no_text": "لم يُرجع التحليل نصاً مقروءاً لهذه الصورة.",
        "no_new": "لا توجد إعلانات ملاحظات جديدة. هذا لا يعني أن المكان خالٍ من العوائق.",
        "crossing": "يمكنني وصف إشارة في صورة مسجلة، لكن لا يمكنني تحديد الوقت الآمن للعبور.",
        "demo": "عرض تجريبي: لم يتم تحليل الصورة المرفوعة. صِل نموذج رؤية لوصفها.",
        "demo_limit": "نتيجة اصطناعية لاختبار التطبيق وقاعدة البيانات فقط.",
        "demo_answer": "عرض تجريبي: لم يحلل الذكاء الاصطناعي هذه الصورة. صِل نموذج رؤية للحصول على إجابات عنها.",
    },
    "fr": {
        "recorded": "Image enregistrée. Les directions sont relatives à la caméra.",
        "uncertain": "Observation possible : ",
        "position": {
            "left": "à gauche",
            "center": "au centre",
            "right": "à droite",
            "unknown": "position incertaine",
        },
        "state": {
            "unknown": "indéterminé",
            "open": "ouverte",
            "closed": "fermée",
            "partly_open": "entrouverte",
            "ascending": "montant",
            "descending": "descendant",
            "red": "rouge",
            "amber": "orange",
            "green": "vert",
            "walk": "un pictogramme de piéton",
            "dont_walk": "une main d'arrêt",
        },
        "door": "La porte semble {state}, {position}.",
        "handle": "Poignée : {position}.",
        "signal": "Le signal {kind} semble montrer {state}, {position}. Ce n'est pas une instruction de traverser.",
        "signal_type": {"pedestrian": "piéton", "vehicle": "routier", "unknown": "non identifié"},
        "restriction": "Panneau de restriction visible : {text}. Le franchissement ne peut pas être déterminé.",
        "quality": {
            "dark": "L'image semble trop sombre. Reprenez une photo avec plus de lumière si possible.",
            "blurred": "L'image semble floue. Stabilisez le téléphone pour la prochaine photo.",
            "glare": "Un reflet masque une partie de l'image. Ajustez la caméra en restant immobile.",
            "obstructed": "La caméra semble partiellement couverte. Vérifiez l'objectif.",
            "poor_framing": "Le sujet est partiellement hors cadre. Recadrez en restant immobile.",
        },
        "find": {
            "found": "Correspondance possible pour {target} : {detail}",
            "not_seen": "{target} n'a pas été identifié dans cette image. Il peut être partiellement caché ou hors champ. Cela ne prouve pas son absence.",
            "uncertain": "Je ne peux pas identifier {target} de façon fiable dans cette image. Il peut être partiellement caché ou hors champ. Essayez un autre angle en restant immobile.",
        },
        "no_text": "Aucun texte lisible n'a été renvoyé pour cette image.",
        "no_new": "Aucune nouvelle annonce. Cela ne signifie pas que les alentours sont dégagés.",
        "crossing": "Je peux décrire un signal enregistré, mais pas déterminer quand traverser sans danger.",
        "demo": "DÉMO : l'image envoyée n'a pas été analysée. Connectez un modèle visuel pour la décrire.",
        "demo_limit": "Réponse synthétique pour tester l'application et la base de données.",
        "demo_answer": "DÉMO : aucune IA n'a examiné cette image. Connectez un modèle visuel pour poser des questions.",
    },
}
CAUTION = {"obstacle", "stairs", "step", "curb", "restriction_sign", "warning_sign"}


def fingerprint(*parts):
    normalized = " ".join(unicodedata.normalize("NFKC", str(p)).casefold().strip() for p in parts)
    return hashlib.sha256(re.sub(r"\s+", " ", normalized).encode()).hexdigest()[:20]


def finding_message(finding, language):
    copy = COPY[language]
    position = copy["position"][finding["position"]]
    state = copy["state"][finding["state"]]
    prefix = copy["uncertain"] if finding["uncertain"] else ""
    if finding["category"] == "traffic_signal":
        # Only enum values enter this sentence, never model-generated instructions.
        return prefix + copy["signal"].format(
            kind=copy["signal_type"][finding["signal_type"]], state=state, position=position
        )
    if finding["category"] == "door":
        message = copy["door"].format(state=state, position=position)
        if finding["handle_position"] != "unknown":
            message += " " + copy["handle"].format(position=copy["position"][finding["handle_position"]])
        return prefix + message
    state_text = "" if finding["state"] == "unknown" else f" · {state}"
    return f"{prefix}{finding['label']} · {position}{state_text}. {finding['detail']}".strip()


def restriction_alerts(result, language="en"):
    return [
        {
            "kind": "restriction_sign",
            "priority": "caution",
            "uncertain": False,
            "message": COPY[language]["restriction"].format(text=sign["text"] or sign["meaning"]),
            "fingerprint": fingerprint("restriction_sign", sign["text"] or sign["meaning"]),
        }
        for sign in result.get("signs", [])
        if sign["restriction"] and not sign["uncertain"]
    ]


def enrich_scene(scene, options=None):
    options = options or ScanOptions()
    result = scene.model_dump()
    if not options.traffic_signals:
        result["findings"] = [f for f in result["findings"] if f["category"] != "traffic_signal"]
    result["language"] = options.language
    result["scan_options"] = options.model_dump()
    result["schema_version"] = 5
    copy = COPY[options.language]
    result["image_quality"]["guidance"] = [
        copy["quality"][issue] for issue in dict.fromkeys(result["image_quality"]["issues"])
    ]
    alerts = restriction_alerts(result, options.language)
    for finding in result["findings"]:
        finding["message"] = finding_message(finding, options.language)
        if finding["category"] == "traffic_signal":
            # Do not expose an additional free-form instruction beside the
            # enum-based signal message. Evidence remains a model observation.
            finding["detail"] = ""
        finding["priority"] = "caution" if finding["category"] in CAUTION else "information"
        finding["fingerprint"] = fingerprint(
            finding["category"],
            finding["label"],
            finding["position"],
            finding["state"],
            finding["handle_position"],
            finding["signal_type"],
            finding["uncertain"],
        )
        if finding["category"] in CAUTION or (
            finding["category"] == "door" and finding["state"] in ("closed", "partly_open")
        ):
            alerts.append(
                {
                    "kind": finding["category"],
                    "priority": finding["priority"],
                    "uncertain": finding["uncertain"],
                    "message": finding["message"],
                    "fingerprint": finding["fingerprint"],
                }
            )
    result["alerts"] = sorted(alerts, key=lambda item: item["priority"] != "caution")
    focus = result["find_result"]
    if options.mode == "find":
        if focus["status"] == "not_requested" or (focus["status"] == "found" and (
            len(words(focus["detail"])) < 3 or uncertain_detection(focus["detail"])
            or uncertain_detection(result["description"])
        )):
            focus["status"] = "uncertain"
        text_region = focus.get('evidence_source') == 'text_region' and bool(result.get('ocr_evidence'))
        if focus["status"] != "found" and not text_region:
            # A model-generated 'No' must not contradict the cautious UI/speech.
            focus["detail"] = ""
            focus["positions"] = []
    focus["target"] = options.target
    focus["message"] = (
        copy["find"][focus["status"]].format(target=options.target, detail=focus["detail"])
        if options.mode == "find" and focus["status"] != "not_requested"
        else ""
    )
    if options.mode == "find":
        if focus.get('evidence_source') == 'text_region' and focus['status'] == 'uncertain' and focus.get('detail'):
            focus['message'] = focus['detail']
        if scene.description == copy["demo"]:
            focus["message"] = copy["demo"] + " " + focus["message"]
        result["description"] = focus["message"]
    return result


def scene_speech(result, style="full", exclude=()):
    copy = COPY.get(result.get("language", "en"), COPY["en"])
    # Automatic full speech falls back to brief when suppressing repeats;
    # the free-form description may contain the same observation again.
    if style == "full" and exclude:
        style = "brief"
    alerts = [a["message"] for a in result.get("alerts", []) if a.get("fingerprint") not in exclude]
    parts = [copy["recorded"], *result.get("image_quality", {}).get("guidance", [])]
    mode = result.get("scan_options", {}).get("mode", "describe")
    focus = result.get("find_result", {}).get("message", "")
    if mode == "find" and focus:
        parts.append(focus)
        # Do not repeat the raw negative description in full/brief/alert speech.
        return " ".join(parts)[:3500]
    if style == "alerts":
        parts.extend(alerts[:3] or [copy["no_new"]])
    elif style == "brief":
        # Do not repeat a long description containing the same suppressed alerts.
        if mode == "read":
            parts.extend(result.get("readable_text", [])[:5] or [copy["no_text"]])
        elif alerts:
            parts.extend(alerts[:2])
        elif result.get("alerts") and exclude:
            parts.append(copy["no_new"])
        elif not focus:
            parts.append(result["description"][:600])
    else:
        parts.extend(alerts)
        parts.append(result["description"])
        parts.extend(f["message"] for f in result.get("findings", []) if f["message"] not in alerts)
        parts.extend(result.get("readable_text", []))
        parts.extend(result.get("limitations", []))
    return " ".join(parts)[:3500]


def requests_crossing_decision(question):
    """Conservative multilingual guard; not a general semantic safety classifier."""
    text = unicodedata.normalize("NFKC", question).casefold()
    return any(
        re.search(pattern, text)
        for pattern in (
            r"\b(?:can|should|may|safe to|when.*(?:can|should))\b.{0,55}\bcross\b",
            r"\b(?:cross now|tell me when to cross)\b",
            r"\b(?:puis.je|dois.je|peux|quand|sans danger)\b.{0,55}\btravers",
            r"(?:هل|متى|فيني|بقدر|اقدر|آمن|امن).{0,45}(?:اعبر|أعبر|اقطع|أقطع|العبور)",
        )
    )


def question_guard(question):
    if requests_crossing_decision(question) or re.search(
        r"\b(?:safe|navigate)\b|\b(?:can|should|may) I (?:walk|go|move)\b", question, re.I
    ):
        return "crossing"
    if re.search(r"\b(?:who is|who are|identify (?:this|that|the) (?:person|woman|man))\b", question, re.I):
        return "identity"
    return None
