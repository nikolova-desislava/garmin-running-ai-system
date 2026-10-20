"""Small display rules shared by live messages and evaluation transcripts."""
import re


def sentence_style(value):
    if value is None:
        return None
    return re.sub(r";\s*([a-z])", lambda match: f". {match[1].upper()}", value).replace(";", ".")


def display_message(message):
    """Hide exact repeated blocks, preserving distinct qualifications and source data."""
    if message.get("role") == "user":
        return message
    result = dict(message)
    seen = set()

    def unique(value):
        value = sentence_style(value)
        key = " ".join(re.sub(r"[*_#]", "", value or "").casefold().split()).rstrip(".! ")
        if not key or key in seen:
            return None
        seen.add(key)
        return value

    result["content"] = unique(message.get("content"))
    result["headline"] = unique(message.get("headline"))
    result["sections"] = [
        {**section, "heading": sentence_style(section["heading"]), "content": content}
        for section in message.get("sections", ())
        if (content := unique(section["content"])) is not None
    ]
    result["limitations"] = [value for item in message.get("limitations", ())
                             if (value := unique(item)) is not None]
    result["follow_up"] = unique(message.get("follow_up"))
    return result
