import re


class IdError(Exception):
    def __init__(self, check_id: str, message: str):
        self.check_id = check_id
        self.message = message
        super().__init__(message)


def hex64(n: int) -> str:
    return format(n, '064x')


def parse_id(text: str) -> int:
    if len(text) <= 100 and re.fullmatch(r'[0-9]+', text):
        n = int(text, 10)
    elif len(text) <= 100 and text.startswith('0x') and re.fullmatch(r'[0-9a-fA-F]+', text[2:]):
        n = int(text[2:], 16)
    else:
        raise IdError('id-format', 'not a token ID; write decimal digits or 0x hex, at most 100 characters')
    if n >= 2 ** 256:
        raise IdError('id-range', 'token IDs are uint256 (0 to 2^256 - 1); this is 2^256 or more')
    return n


def lines(text: str):
    for line in text.split('\n'):
        line = line.strip(' \t\r')
        if line and not line.startswith('#'):
            yield line


def spellings(core: str):
    if len(core) > 100:
        return []
    matches = []
    seen = set()
    if re.fullmatch(r'[0-9]+', core):
        n = int(core, 10)
        if n < 2 ** 256 and core != hex64(n):
            matches.append((n, 'decimal digits'))
            seen.add(n)
    if re.fullmatch(r'0x[0-9a-f]+', core, re.IGNORECASE):
        n = int(core[2:], 16)
        if n < 2 ** 256 and n not in seen:
            matches.append((n, 'a 0x prefix'))
            seen.add(n)
    elif len(core) == 64 and re.fullmatch(r'[0-9a-fA-F]+', core):
        n = int(core, 16)
        if n < 2 ** 256 and n not in seen and core != hex64(n) and core.lower() == hex64(n):
            matches.append((n, 'upper-case hex'))
            seen.add(n)
    elif len(core) < 64 and re.fullmatch(r'[0-9a-fA-F]+', core):
        n = int(core, 16)
        if n < 2 ** 256 and n not in seen:
            matches.append((n, 'no zero padding'))
            seen.add(n)
    return matches


def spelling(core: str, n: int):
    if core == hex64(n) or len(core) > 100:
        return None
    if re.fullmatch(r'[0-9]+', core) and int(core, 10) == n:
        return 'decimal digits'
    if re.fullmatch(r'0x[0-9a-f]+', core, re.IGNORECASE) and int(core[2:], 16) == n:
        return 'a 0x prefix'
    if len(core) == 64 and re.fullmatch(r'[0-9a-fA-F]+', core) and core.lower() == hex64(n):
        return 'upper-case hex'
    if len(core) < 64 and re.fullmatch(r'[0-9a-fA-F]+', core) and int(core, 16) == n:
        return 'no zero padding'
    return None
