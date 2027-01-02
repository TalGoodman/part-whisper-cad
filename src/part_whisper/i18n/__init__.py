"""The texts of our own code in the languages of the interface.

Everything inside PartWhisper is English: recipes, results, saved parts and what the AI reads. The
translation happens at the edge, when a text is shown. The catalog in `texts/` says how every
English text reads in the other languages, and docs/TRANSLATING.md says how to add one.

Owner: web-ui.
"""

from part_whisper.i18n.catalog import LANGUAGES, CatalogError, Language
from part_whisper.i18n.engine import Translator, gaps, is_ours, number, translate

__all__ = [
    "LANGUAGES",
    "CatalogError",
    "Language",
    "Translator",
    "gaps",
    "is_ours",
    "number",
    "translate",
]
