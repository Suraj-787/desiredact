"""Build the Presidio AnalyzerEngine used by DesiRedact.

* default English recognizers (EMAIL, PHONE, PERSON via spaCy, ...)
* Presidio's Indian recognizers, which ship **disabled** (``enabled: false`` in
  presidio_analyzer/conf/default_recognizers.yaml) and are enabled here explicitly, unchanged
* our custom recognizers (UPI_ID, IFSC)
"""

from __future__ import annotations

import logging
from functools import lru_cache
from typing import Iterable, List, Optional

from presidio_analyzer import AnalyzerEngine, RecognizerRegistry, RecognizerResult
from presidio_analyzer.context_aware_enhancers import LemmaContextAwareEnhancer
from presidio_analyzer.nlp_engine import NlpEngineProvider
from presidio_analyzer.predefined_recognizers import (
    InAadhaarRecognizer,
    InGstinRecognizer,
    InPanRecognizer,
    InPassportRecognizer,
    InVehicleRegistrationRecognizer,
    InVoterRecognizer,
)

from .recognizers import IfscRecognizer, UpiIdRecognizer

logger = logging.getLogger(__name__)

SPACY_MODEL = "en_core_web_lg"
DEFAULT_SCORE_THRESHOLD = 0.5
CONTEXT_BOOST = 0.4
LANGUAGE = "en"

INDIAN_BUILTIN_RECOGNIZERS = (
    InAadhaarRecognizer,
    InPanRecognizer,
    InVehicleRegistrationRecognizer,
    InVoterRecognizer,
    InPassportRecognizer,
    InGstinRecognizer,
)
INDIAN_BUILTIN_ENTITIES = (
    "IN_AADHAAR",
    "IN_PAN",
    "IN_VEHICLE_REGISTRATION",
    "IN_VOTER",
    "IN_PASSPORT",
    "IN_GSTIN",
)
CUSTOM_ENTITIES = ("UPI_ID", "IFSC")


def _nlp_engine():
    config = {
        "nlp_engine_name": "spacy",
        "models": [{"lang_code": LANGUAGE, "model_name": SPACY_MODEL}],
    }
    return NlpEngineProvider(nlp_configuration=config).create_engine()


def build_registry(nlp_engine=None) -> RecognizerRegistry:
    registry = RecognizerRegistry(supported_languages=[LANGUAGE])
    registry.load_predefined_recognizers(languages=[LANGUAGE], nlp_engine=nlp_engine)
    loaded = {r.name for r in registry.recognizers}
    for cls in INDIAN_BUILTIN_RECOGNIZERS:
        if cls.__name__ not in loaded:
            registry.add_recognizer(cls())
    registry.add_recognizer(UpiIdRecognizer())
    registry.add_recognizer(IfscRecognizer())
    return registry


@lru_cache(maxsize=4)
def build_analyzer(score_threshold: float = DEFAULT_SCORE_THRESHOLD) -> AnalyzerEngine:
    """Create (once per threshold) the DesiRedact analyzer."""
    nlp_engine = _nlp_engine()
    enhancer = LemmaContextAwareEnhancer(
        # Presidio default is 0.35: InPassportRecognizer (base 0.1) then peaks at 0.45 even
        # with "passport" next to it, i.e. never passes a 0.5 threshold. 0.4 lets weak
        # built-in patterns pass *only* with context, without editing the recognizers.
        context_similarity_factor=CONTEXT_BOOST,
        context_prefix_count=5,
        context_suffix_count=3,  # also catch "HDFC0001234 is my IFSC"
        context_matching_mode="whole_word",  # 'bank' must not fire on 'okhdfcbank'
    )
    return AnalyzerEngine(
        nlp_engine=nlp_engine,
        registry=build_registry(nlp_engine),
        context_aware_enhancer=enhancer,
        default_score_threshold=score_threshold,
        supported_languages=[LANGUAGE],
    )


def analyze(
    text: str,
    entities: Optional[Iterable[str]] = None,
    score_threshold: Optional[float] = None,
) -> List[RecognizerResult]:
    """Run the analyzer and return results sorted by position.

    Overlaps are not resolved here (that is the redactor's job in step 2).
    """
    analyzer = build_analyzer()
    results = analyzer.analyze(
        text=text,
        language=LANGUAGE,
        entities=list(entities) if entities else None,
        score_threshold=score_threshold,
    )
    results.sort(key=lambda r: (r.start, -r.score))
    for r in results:  # never log raw values: type + position + score only
        logger.debug("found %s at %d-%d score=%.2f", r.entity_type, r.start, r.end, r.score)
    return results
