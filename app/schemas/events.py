from pydantic import BaseModel, Field
from typing import Optional, Any
from datetime import datetime
from enum import Enum
from typing import List, Dict
from llama_index.core.workflow import (
    Context,
    Event,
)


class ResultsAggregatedEvent(Event):
    """Triggered when all results are aggregated."""
    job_id: str
    aggregated_results: Dict[str, Any]

class SlideAnalysisEvent(Event):
    """Represents a single slide to analyze."""
    job_id: str
    slide_number: int
    slide_path: str


class SlideParsedEvent(Event):
    """Represents parsed data of a slide."""
    job_id: str
    slide_number: int
    slide_path: str
    has_info: bool
    detection_reasoning: str
    content_types: List[str]
    llamaparse_data: Dict[str, Any]

class SlideDetectionEvent(Event):
    """Event emitted after detecting content on a slide."""
    job_id: str
    slide_number: int
    slide_path: str
    has_info: bool
    reasoning: str
    content_types: List[str]

class ParseRequestEvent(Event):
    """Request parsing for a slide with content."""
    job_id: str
    slide_number: int
    slide_path: str
    detection: SlideDetectionEvent  # Contains detection results