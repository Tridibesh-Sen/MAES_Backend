import re

# Matches actual HTML/XML tags (e.g. <script>, </student_input>, <img src=...>, <!--...-->)
# while preserving mathematical inequalities such as "x < y and y > z" or "a < 5".
_HTML_TAG_RE = re.compile(
    r"<!--[\s\S]*?-->|<\/?[a-zA-Z_][a-zA-Z0-9_:-]*(?:\s+[^<>]*)?\/?>",
    re.IGNORECASE,
)


def sanitize_student_input(text: str) -> str:
    """
    Sanitizes user input to prevent prompt injection and XSS.
    Strips HTML/XML tags using a tag-aware pattern that preserves
    mathematical comparison operators (<, >) and limits length to 2000 chars.
    """
    if not text:
        return ""

    text = text[:2000]
    clean_text = _HTML_TAG_RE.sub("", text)
    return clean_text.strip()


def wrap_for_llm(sanitized_text: str) -> str:
    """
    Wraps student input in XML tags so the LLM treats it strictly as data,
    defending against prompt injection.
    """
    return f"<student_input>\n{sanitized_text}\n</student_input>"
