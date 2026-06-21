from dataclasses import dataclass
from datetime import datetime


@dataclass(slots=True)
class HistoryEntry:
    entry_id: str
    created_at: datetime

    mode_key: str
    action_key: str
    action_title: str

    source_kind: str
    source_label: str

    preview_text: str
    response_text: str