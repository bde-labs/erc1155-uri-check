import json
import re

MAX_JSON_DEPTH = 64
_NESTING_TOKEN_RE = re.compile(r'"(?:[^"\\]|\\[\s\S])*(?:"|\\?$)|[\[\]{}]')


def _check_json_depth(text: str):
    depth = 0
    for match in _NESTING_TOKEN_RE.finditer(text):
        token = match.group(0)
        if token == '[' or token == '{':
            depth += 1
            if depth > MAX_JSON_DEPTH:
                raise JsonProblem('nested too deep')
        elif token == ']' or token == '}':
            if depth > 0:
                depth -= 1


class JsonProblem(Exception):
    def __init__(self, message: str):
        self.message = message
        super().__init__(message)


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise JsonProblem('duplicate key ' + json.dumps(key))
        result[key] = value
    return result


def _constant(value):
    raise JsonProblem('NaN and Infinity are not JSON')


def _integer(value):
    if len(value.lstrip('-')) > 100:
        raise JsonProblem('integer longer than 100 digits')
    return int(value)


def _trailing(text):
    inside = False
    escaped = False
    for i, char in enumerate(text):
        if inside:
            if escaped:
                escaped = False
            elif char == '\\':
                escaped = True
            elif char == '"':
                inside = False
        elif char == '"':
            inside = True
        elif char == ',':
            j = i + 1
            while j < len(text) and text[j] in ' \t\r\n':
                j += 1
            if j < len(text) and text[j] in '}]':
                return i, text[j]
    return None


def load_json(data: bytes):
    if len(data) > 1000000:
        raise JsonProblem('larger than 1000000 bytes')
    try:
        text = data.decode('utf-8')
    except UnicodeDecodeError:
        raise JsonProblem('not UTF-8')
    _check_json_depth(text)
    try:
        return json.loads(text, object_pairs_hook=_pairs, parse_constant=_constant, parse_int=_integer)
    except RecursionError:
        raise JsonProblem('nested too deep')
    except json.JSONDecodeError as error:
        trailing = _trailing(text)
        if trailing and trailing[0] <= error.pos:
            i, closing = trailing
            line = text.count('\n', 0, i) + 1
            column = i - text.rfind('\n', 0, i)
            raise JsonProblem('not valid JSON: trailing comma before "%s" (line %d, column %d)' % (closing, line, column))
        raise JsonProblem('not valid JSON (line %d, column %d)' % (error.lineno, error.colno))
