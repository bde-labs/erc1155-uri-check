import re
from .ids import hex64


def substitute(text: str, n: int) -> str:
    return text.replace('{id}', hex64(n))


def variants(text: str):
    seen = set()
    for match in re.finditer(r'\{id\}|%7bid%7d', text, re.IGNORECASE):
        value = match.group()
        if value != '{id}' and value not in seen:
            seen.add(value)
            yield value


def segment(uri: str) -> str:
    return re.split(r'[?#]', uri, maxsplit=1)[0].rsplit('/', 1)[-1]


def pattern(name: str):
    parts = name.split('{id}')
    if len(parts) == 1:
        return None
    expression = re.escape(parts[0]) + '(.+)' + re.escape(parts[1])
    for part in parts[2:]:
        expression += r'(?:\1)' + re.escape(part)
    return re.compile(expression, re.DOTALL)
