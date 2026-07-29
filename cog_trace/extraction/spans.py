from __future__ import annotations

import re
from dataclasses import dataclass

from cog_trace.core.schema import NormalizedEvent, content_hash


@dataclass(frozen=True)
class SourceSpan:
    span_id: str
    event_id: str
    text: str
    start: int
    end: int
    content_hash: str

    def to_dict(self) -> dict[str, object]:
        return {
            "span_id": self.span_id,
            "event_id": self.event_id,
            "text": self.text,
            "start": self.start,
            "end": self.end,
            "content_hash": self.content_hash,
        }


_BOUNDARY = re.compile(r"(?<=[.!?。！？])(?:[ \t]+|(?=\n))|\n+")


def segment_event(event: NormalizedEvent, max_chars: int = 1200) -> list[SourceSpan]:
    """Split an event deterministically while preserving exact offsets."""
    text = event.raw_text
    if not text:
        return []
    boundaries = [0, *(match.end() for match in _BOUNDARY.finditer(text)), len(text)]
    ranges: list[tuple[int, int]] = []
    for left, right in zip(boundaries, boundaries[1:]):
        while left < right and text[left].isspace():
            left += 1
        while right > left and text[right - 1].isspace():
            right -= 1
        while right - left > max_chars:
            cut = text.rfind(" ", left, left + max_chars + 1)
            if cut <= left:
                cut = left + max_chars
            ranges.append((left, cut))
            left = cut
            while left < right and text[left].isspace():
                left += 1
        if left < right:
            ranges.append((left, right))

    spans: list[SourceSpan] = []
    for index, (start, end) in enumerate(ranges):
        exact = text[start:end]
        spans.append(
            SourceSpan(
                span_id=f"{event.event_id}:s{index}",
                event_id=event.event_id,
                text=exact,
                start=start,
                end=end,
                content_hash=content_hash(exact),
            )
        )
    return spans


def segment_events(events: list[NormalizedEvent]) -> dict[str, SourceSpan]:
    return {span.span_id: span for event in events for span in segment_event(event)}
