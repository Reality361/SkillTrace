"""Privacy filtering for structured attributes."""

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass, field

MASK = "[redacted]"
KEY = re.compile(r"[A-Za-z][A-Za-z0-9_.-]{0,63}\Z")
LABEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.+/-]{0,127}\Z")
SECRET = re.compile(r"authorization|password|passwd|credential|secret|api[_-]?key|access[_-]?token|refresh[_-]?token|private[_-]?key|cookie|(^|[_.-])env(ironment)?($|[_.-])|email|phone", re.I)
CONTENT = re.compile(r"prompt|response|messages?|stack|traceback|stdout|stderr|file_content|(^|[_.-])(argv|args|command|body|content|payload|detail|url|path|filename|user|reviewer)($|[_.-])", re.I)
PATTERNS = tuple(map(re.compile, (
    r"(?i)\b(?:Bearer|Basic)\s+[\w./+=-]+|\b(?:sk-(?:proj-)?|gh[pousr]_|github_pat_|AKIA|ASIA)[A-Za-z0-9_-]{10,}",
    r"(?i)\b(?:api[_-]?key|password|secret|access[_-]?token)\s*[:=]\s*[^,\s;]+",
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|$)",
    r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}",
    r"\b[a-zA-Z][a-zA-Z0-9+.-]*://[^\s<>]+",
    r"(?<![\w])(?:[A-Za-z]:[\\/]|\\\\|/(?:home|Users|tmp|var|etc|mnt|private)/)[^\r\n<>\"']+",
)))
LABELS = set("""name kind skill model provider tool status source unit currency usage_id operation
    error_type case_id condition_id step_id workflow_id method pricing_source pricing_effective_date
    reference decision version checkpoint_status calculation_method""".split())


@dataclass(frozen=True)
class Redactor:
    capture_content: bool = False
    redact_fields: frozenset[str] = field(default_factory=frozenset)
    text_patterns: tuple[str, ...] = ()
    max_text: int = 2000
    _patterns: tuple = field(init=False, repr=False)

    def __post_init__(self):
        if not 1 <= self.max_text <= 65536:
            raise ValueError("max_text must be between 1 and 65536")
        object.__setattr__(self, "redact_fields", frozenset(key.casefold() for key in self.redact_fields))
        object.__setattr__(self, "_patterns", tuple(map(re.compile, self.text_patterns)))

    def text(self, value):
        if len(value) > self.max_text * 4:
            return MASK
        for pattern in (*PATTERNS, *self._patterns):
            value = pattern.sub(MASK, value)
        return value[:self.max_text]

    def attributes(self, value):
        if not isinstance(value, Mapping):
            raise TypeError("Attributes must be a mapping")
        return self._value(value, "", 0)

    def _value(self, value, key, depth):
        if depth > 24 or key.casefold() in self.redact_fields or SECRET.search(key):
            return MASK
        if not self.capture_content and CONTENT.search(key):
            return MASK
        if isinstance(value, str):
            cleaned = self.text(value)
            safe_label = key in LABELS and LABEL.fullmatch(cleaned) and ("/" not in cleaned or key in ("model", "provider"))
            return cleaned if self.capture_content or safe_label else MASK
        if type(value) is float:
            return value if math.isfinite(value) else None
        if value is None or type(value) in (bool, int):
            return value
        if isinstance(value, Mapping):
            return {
                child: self._value(item, child, depth + 1)
                for child, item in value.items()
                if isinstance(child, str) and KEY.fullmatch(child) and self.text(child) == child
            }
        if isinstance(value, (list, tuple)):
            return [self._value(item, key, depth + 1) for item in value]
        return MASK
