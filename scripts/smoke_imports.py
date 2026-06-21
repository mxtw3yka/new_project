import importlib
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

MODULES = [
    "application.dto.archive_ingestion",
    "application.dto.run_action",
    "application.dto.single_file_ingestion",
    "application.dto.text_submit",
    "application.usecase.archive_ingestion_use_case",
    "application.usecase.file_ingestion_use_case",
    "application.usecase.run_action_use_case",
    "application.usecase.text_submit_usecase",
    "config",
    "context.context_manager",
    "feedback.log_feedback",
    "generate",
    "keyboard",
    "logger",
    "routers.analysis_flow",
    "routers.feedback_flow",
    "routers.file_flow",
    "routers.mode_flow",
    "routers.my_code",
    "routers.start_menu",
    "services.archive_policy",
    "services.archive_extractor_service",  # или archive_extractor_service, если уже переименовал
    "services.code_processor",
    "services.content_detector",
    "services.file_content_service",
    "services.language_detection_service",
    "services.mode_routing",
    "states",
    "utils.download",
    "utils.hashing",
    "utils.markdown",
    "utils.splitter",
]

failed = []

for module_name in MODULES:
    try:
        importlib.import_module(module_name)
    except Exception as exc:
        failed.append((module_name, repr(exc)))

if failed:
    print("Smoke import check failed:")
    for module_name, error in failed:
        print(f"- {module_name}: {error}")
    sys.exit(1)

print("Smoke import check passed.")