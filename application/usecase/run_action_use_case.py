import prompts
from application.dto.run_action import RunActionCommand, RunActionResult


class RunActionUseCase:
    def __init__(self, code_processor, context_manager):
        self.code_processor = code_processor
        self.context_manager = context_manager

    async def execute(self, cmd: RunActionCommand) -> RunActionResult:
        context = await self.context_manager.get_context(cmd.user_id)
        if not context or not context.code:
            return RunActionResult(
                kind="missing_context",
                action_key=cmd.action_key,
            )

        code = context.code
        language = context.language
        is_from_file = context.is_from_file
        metadata = context.metadata or {}
        detected_kind = metadata.get("detected_kind")
        query_preview = (code or "")[:500]

        mode = prompts.get_mode_by_action_key(cmd.action_key)
        mode_data = prompts.get_mode_by_key_or_title(mode) or {}
        action_data = mode_data.get("actions", {}).get(cmd.action_key)

        if not action_data:
            return RunActionResult(
                kind="unknown_action",
                mode=mode,
                action_key=cmd.action_key,
                detected_kind=detected_kind,
                language=language,
                query_preview=query_preview,
            )

        try:
            result = await self.code_processor.process(
                code=code,
                mode=mode,
                user_id=cmd.user_id,
                action_key=cmd.action_key,
                is_from_file=is_from_file,
            )
        except Exception as exc:
            return RunActionResult(
                kind="process_error",
                mode=mode,
                action_key=cmd.action_key,
                detected_kind=detected_kind,
                language=language,
                error_message=str(exc),
                query_preview=query_preview,
            )

        if not result["success"]:
            return RunActionResult(
                kind="action_error",
                mode=mode,
                action_key=cmd.action_key,
                detected_kind=detected_kind,
                language=language,
                error_message=result["message"],
                query_preview=query_preview,
            )

        return RunActionResult(
            kind="action_ok",
            mode=mode,
            action_key=cmd.action_key,
            detected_kind=detected_kind,
            language=language,
            response_text=result["message"],
            query_preview=query_preview,
        )
