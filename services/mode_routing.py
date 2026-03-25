DEFAULT_MODE_BY_KIND = {
    "code": "code_review",
    "diff": "diff_review",
    "log": "log_analysis",
    "config": "config_review",
    "json_data": "json_analysis",
}


def get_default_mode_for_kind(kind: str) -> str:
    return DEFAULT_MODE_BY_KIND.get(kind, "code_review")
