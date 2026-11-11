"""Bounded local-answer checks. These rules are not an accuracy classifier.

OCR scores are engine scores, not calibrated probabilities. A fluent caption is
not evidence of printed text, a monetary value, or an object's absence.
"""

import re
import unicodedata
from dataclasses import dataclass

PIPELINE_REVISION = "evidence-0.8.2.1"
OCR_MIN_SCORE = 0.65
MESSAGES = {
    "en": {
        "caption": "I cannot verify the text or numbers suggested by the visual model. Check the detected text separately; OCR can also be wrong.",
        "no_text": "I couldn't read the text clearly. Try a clearer photo.",
        "ocr": "Detected text (may contain OCR errors):",
        "money": "I cannot confirm a denomination or monetary value from this image.",
        "constraint": "I could not produce a reliable description that follows your requested wording. Try a clearer frame or a simpler request.",
        "find": "I could not reliably identify the requested object in this image. It may be partly hidden or outside the camera view.",
    },
    "fr": {
        "caption": "Je ne peux pas vérifier le texte ou les nombres proposés par le modèle visuel. Consultez le texte détecté séparément ; l’OCR peut aussi se tromper.",
        "no_text": "Je n’ai pas pu lire le texte clairement. Essayez une photo plus nette.",
        "ocr": "Texte détecté (peut contenir des erreurs d’OCR) :",
        "money": "Je ne peux pas confirmer une valeur faciale ou monétaire à partir de cette image.",
        "constraint": "Je ne peux pas produire une description fiable respectant la formulation demandée. Essayez une image plus nette ou une demande plus simple.",
        "find": "Je ne peux pas identifier l’objet demandé de façon fiable dans cette image. Il peut être partiellement caché ou hors champ.",
    },
}


def folded(text):
    return "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c))


def words(text):
    # A hyphenated word or French elision counts as one word; punctuation does not.
    return re.findall(r"[^\W_]+(?:['’\-][^\W_]+)*", text, re.UNICODE)


NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    "un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5,
    "sept": 7, "huit": 8, "neuf": 9, "dix": 10, "onze": 11, "douze": 12,
}


@dataclass(frozen=True)
class QuestionIntent:
    kind: str = "visual"
    word_count: int | None = None
    one_sentence: bool = False
    no_brand: bool = False


def question_intent(original, english):
    original = folded(original)
    text = original + " " + folded(english)
    # Parse original-language constraints as well, so translation cannot erase them.
    count = re.search(r"\b(\d+|" + "|".join(NUMBER_WORDS) + r")\s+(?:words?|mots?)\b", text)
    count = (int(count[1]) if count[1].isdigit() else NUMBER_WORDS[count[1]]) if count else None
    no_brand = bool(re.search(
        r"\b(?:without|sans|avoid|exclude|omit|no|not|pas|mentionne pas|mentionnez pas)\b.{0,50}\b(?:brands?|marques?)\b",
        text,
    ))
    one_sentence = bool(re.search(r"\b(?:one|1|une|single)\s+(?:sentence|phrase)\b", text))
    kind = _question_kind(original)
    if kind == "visual":
        kind = _question_kind(folded(english))
    return QuestionIntent(kind, count, one_sentence, no_brand)


def _question_kind(text):
    if re.search(r"\b(?:denomination|banknote|dollars?|euros?|money|currency|billet|valeur|monnaie)\b|[$€£]", text):
        kind = "value"
    elif re.search(r"\b(?:describe|description|decris|decrivez|decrire)\b|\blooks? like\b", text):
        kind = "describe"
    elif re.search(
        r"\b(?:what(?: is| are|['’]s) (?:the )?(?:prices?|costs?)|"
        r"how much\b.{0,45}\b(?:costs?|worth)|what (?:does|do)\b.{0,45}\bcost|"
        r"quel(?:le)?(?: est)? (?:le |la )?(?:prix|cout|montant)|"
        r"combien\b.{0,35}\b(?:coute|coutent)|(?:coute|coutent) combien)\b",
        text,
    ):
        kind = "value"
    elif re.search(
        r"\b(?:read|lis|lire|lisez|written|ecrit|ecrits|texte|text|translate|traduire|traduis|traduisez)\b|"
        r"\b(?:sign|label|word|writing|panneau|etiquette|mot).{0,35}\b(?:mean|means|meaning|signifie|signification)\b|"
        r"\b(?:meaning|signification|signifie).{0,35}\b(?:sign|label|word|panneau|mot)\b|"
        r"\b(?:what|which).{0,50}\b(?:brand|label|says?|number)\b|"
        r"\b(?:quelle?|que).{0,50}\b(?:marque|etiquette|numero|dit|disait)\b",
        text,
    ):
        kind = "read"
    elif re.search(r"\b(?:find|locate|trouve|trouver|visible)\b|\b(?:where|ou) (?:is|are|est|sont)\b|\bcan you see\b|\bvois.tu\b", text):
        kind = "find"
    else:
        kind = "visual"
    return kind


def refers_to_past_photo(question):
    return bool(re.search(
        r"\b(?:earlier|previously|before|ago|tout a l'heure|auparavant|avant)\b|"
        r"\b(?:last|previous|saved|old) (?:sign|photo|picture|image|frame|label|door)\b|"
        r"\b(?:dernier(?:e)?|precedent(?:e)?|ancien(?:ne)?) (?:panneau|photo|image|etiquette|porte)\b|"
        r"\b(?:panneau|photo|image|etiquette|porte) (?:precedent(?:e)?|enregistre(?:e)?)\b",
        folded(question).replace("’", "'"),
    ))


def unsupported_caption(text):
    """Conservatively withhold numerical/printed-text claims from generative prose.

    Do not 'verify' a caption merely because one OCR number overlaps: that does
    not establish its currency, meaning or association with the described object.
    Ordinary 'a/one/un/une' noun phrases remain possible descriptions.
    """
    value = folded(text)
    return bool(
        re.search(r"\d|[$€£]", value)
        or re.search(r"\b(?:zero|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|million|deux|trois|quatre|cinq|sept|huit|neuf|dix|vingt|trente|quarante|cinquante|soixante|cent|mille|dollars?|euros?|denomination)\b", value)
        or re.search(r"\b(?:says?|reads?|written|printed|spells?|labelled|labeled|inscription|ecrit|imprime|indique|marque|brand)\b", value)
        or re.search(r"\b(?:poster|sign|label)\s+(?:of|for|with the words|showing the words)\b", value)
        or re.search(r'["“«][^"”»]+["”»]', text)
        or re.search(r"\b[A-Z]{3,}\b", text)
        or re.search(r"\b[A-Z][a-z]+\s+[A-Z][a-z]+\b", text)
    )


def uncertain_detection(text):
    value = folded(text)
    return bool(re.search(
        r"\b(?:no|not|cannot|can't|isn't|aren't|without|absent|unclear|uncertain|maybe|might|possibly|could|unable|non|pas|aucun|aucune|incertain|impossible|peut.etre|ne)\b|(?:لا|لم)", value
    ))


def local_find_status(text, target):
    target_words = [w for w in words(folded(target)) if w not in {"a", "an", "the", "my"}]
    has_target = target_words and all(re.search(r"\b" + re.escape(w) + r"\b", folded(text)) for w in target_words)
    # Bare Yes/No contains no observable evidence. Never upgrade an ambiguous miss.
    if len(words(text)) < 5 or not has_target or uncertain_detection(text) or unsupported_caption(text):
        return "uncertain"
    return "found"


def model_abstention(text):
    """Recognize whole-answer status labels without rejecting short real answers."""
    value = re.sub(r"\s+", " ", folded(text)).strip(" .!?\"'“”‘’[]()<>`")
    value = re.sub(r"^(?:answer|reponse|assistant)\s*:\s*", "", value)
    return value in {
        "unanswerable", "not answerable", "unknown", "n/a", "na",
        "insufficient information", "sans reponse", "inconnu", "inconnue", "indeterminable",
    }


def constraint_errors(answer, intent, ocr_text):
    errors = []
    if model_abstention(answer):
        errors.append("explain uncertainty in a sentence instead of returning a status label")
    if intent.word_count is not None and len(words(answer)) != intent.word_count:
        errors.append(f"use exactly {intent.word_count} words in the final language")
    if intent.one_sentence and len([s for s in re.split(r"[.!?]+", answer) if s.strip()]) != 1:
        errors.append("use one sentence")
    value = folded(answer)
    if intent.kind == "describe" and (len(words(answer)) < 4 or not re.search(
        r"\b(?:is|are|has|have|with|visible|appears|looks|holding|contains|est|sont|avec|semble|tient|possede|presente)\b", value
    )):
        errors.append("describe visible physical features in a sentence, not a label or a brand alone")
    if intent.no_brand:
        # Treat printed words as potential brands; allow only common descriptive
        # words to overlap. This is deliberately conservative, not brand recognition.
        common = set("a an the is are with and of in on this it bottle cup glass plastic clear blue red green black white water transparent cap label une un le la les des du de est sont avec et en sur cette elle bouteille tasse verre plastique bleu bleue rouge vert verte noir noire blanc blanche eau transparente bouchon etiquette".split())
        printed = {folded(w) for line in ocr_text for w in words(line) if len(w) >= 3} - common
        if any(re.search(r"\b" + re.escape(token) + r"\b", value) for token in printed):
            errors.append("omit names from the printed label")
        if re.search(r"\b(?:brand|marque|called|named|appele|nomme)\b", value):
            errors.append("omit brand names")
        # A missing OCR label must not make an invented/lowercase brand acceptable.
        # Unknown vocabulary is declined rather than claimed to be brand-free.
        generic = common | set("i you we can see there appears looks has have holds held holding contains standing sitting tall small large short long round square narrow wide cylindrical shaped shiny smooth dark light brown yellow orange purple pink grey gray silver metal wooden white opaque translucent empty full sealed open closed capped striped spotted beside behind under above next near front hand person table chair door window room wall object container liquid lid handle base curved top bottom l d ce cet ces c cette il elle on je vois peut semble parait a tient tenue tenu contient debout petit petite grand grande long longue court courte rond ronde carre carree etroit etroite large cylindrique brillant brillante lisse sombre clair claire jaune orange violet violette rose gris grise marron argente argentee metallique bois opaque translucide vide plein pleine ferme fermee ouvert ouverte raye rayee a cote derriere dessous dessus devant main personne table chaise porte fenetre piece mur objet recipient liquide couvercle anse base courbe haut bas possible observation est visible fond tient photo image".split())
        tokens = [folded(w).replace("’", "'").split("'")[-1] for w in words(answer)]
        if any(token not in generic for token in tokens):
            errors.append("use generic physical words only; omit unknown names")
    if unsupported_caption(answer):
        errors.append("omit unverified numbers, writing and named labels")
    return errors
