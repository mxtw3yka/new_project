class FileContentService:
    DEFAULT_ENCODINGS = ("utf-8", "utf-8-sig", "cp1251")

    def decode_bytes(
        self,
        payload: bytes | str | None,
        *,
        allow_lossy_utf8: bool = False,
    ) -> str | None:
        if payload is None:
            return ""

        if isinstance(payload, str):
            return payload

        if not isinstance(payload, bytes | bytearray):
            return None

        raw = bytes(payload)

        if not raw:
            return ""

        for encoding in self.DEFAULT_ENCODINGS:
            try:
                return raw.decode(encoding)
            except UnicodeDecodeError:
                continue

        if allow_lossy_utf8:
            return raw.decode("utf-8", errors="ignore")

        return None

    def looks_like_unsupported_text_content(self, text: str) -> bool:
        if not text:
            return False

        if "\x00" in text:
            return True

        control_chars = 0
        for ch in text:
            code = ord(ch)
            if code < 32 and ch not in ("\n", "\r", "\t"):
                control_chars += 1

        ratio = control_chars / max(len(text), 1)
        return ratio > 0.05

    def normalize_text(self, text: str | None) -> str:
        return (text or "").replace("\ufeff", "").strip()
