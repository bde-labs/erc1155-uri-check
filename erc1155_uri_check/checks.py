import json
import re
from dataclasses import dataclass, field
from typing import List, Mapping, Optional
from . import ids, template, metadata


def show(text: str) -> str:
    return text if re.fullmatch(r'[!-~]+', text) else json.dumps(text)


@dataclass(frozen=True)
class Finding:
    target: str
    check_id: str
    severity: str
    message: str


@dataclass(frozen=True)
class Row:
    id_text: str
    file: Optional[str]
    present: Optional[bool]


@dataclass
class Report:
    findings: List[Finding] = field(default_factory=list)
    rows: List[Row] = field(default_factory=list)

    @property
    def has_error(self):
        return any(f.severity == 'error' for f in self.findings)


def _metadata(report, name, data, n, standard):
    def add(check, severity, message):
        report.findings.append(Finding(show(name), check, severity, message))
    try:
        doc = metadata.load_json(data)
    except metadata.JsonProblem as error:
        add('json', 'error', error.message)
        return
    if not isinstance(doc, dict):
        add('json', 'error', 'top level must be an object')
        return
    for key in ('name', 'decimals', 'description', 'image', 'properties'):
        if key not in doc:
            continue
        value = doc[key]
        if key in ('name', 'description', 'image'):
            if not isinstance(value, str):
                add('type', 'error', '"%s" must be a string' % key)
        elif standard != 'erc1155':
            # decimals and properties are ERC-1155 fields. In erc721 mode they get only the erc1155-field info below.
            continue
        elif key == 'decimals' and type(value) is not int:
            add('type', 'error', '"decimals" must be an integer; a float, a string or a boolean is not')
        elif key == 'properties' and not isinstance(value, dict):
            add('type', 'error', '"properties" must be an object')
    if standard == 'erc1155' and 'localization' in doc:
        loc = doc['localization']
        if not isinstance(loc, dict):
            add('localization', 'error', '"localization" must be an object')
        else:
            for key in ('uri', 'default', 'locales'):
                if key not in loc:
                    add('localization', 'error', '"localization" lacks "%s"' % key)
            if 'uri' in loc:
                if not isinstance(loc['uri'], str):
                    add('localization', 'error', '"localization.uri" must be a string')
                elif '{locale}' not in loc['uri']:
                    add('localization', 'warning', '"localization.uri" has no {locale}; the standard says it should')
            if 'default' in loc and not isinstance(loc['default'], str):
                add('localization', 'error', '"localization.default" must be a string')
            locales_valid = isinstance(loc.get('locales'), list) and all(isinstance(x, str) for x in loc['locales'])
            if 'locales' in loc and not locales_valid:
                add('localization', 'error', '"localization.locales" must be a list of strings')
            if isinstance(loc.get('default'), str) and locales_valid and loc['default'] not in loc['locales']:
                add('localization', 'warning', '"localization.default" is %s, which is not in "localization.locales"' % json.dumps(loc['default']))
    if standard == 'erc1155':
        stack = [('', doc)]
        while stack:
            path, value = stack.pop()
            if isinstance(value, str) and '{id}' in value:
                add('substituted', 'info', '%s becomes %s' % (show(path), json.dumps(template.substitute(value, n))))
            elif isinstance(value, dict):
                stack.extend((path + '.' + key if path else key, item) for key, item in reversed(list(value.items())))
            elif isinstance(value, list):
                stack.extend(('%s[%d]' % (path, i), value[i]) for i in range(len(value) - 1, -1, -1))
    for key in doc:
        if key not in ('name', 'decimals', 'description', 'image', 'properties', 'localization'):
            add('field-unknown', 'info', "%s is not a field of the standard's schema; allowed" % json.dumps(key))
        elif standard == 'erc721' and key in ('decimals', 'properties', 'localization'):
            add('erc1155-field', 'info', '"%s" is an ERC-1155 field; the ERC-721 schema has only name, description and image' % key)


def check_collection(uri: str, ids_text: str, files: Mapping[str, bytes], standard: str = 'erc1155') -> Report:
    if standard not in ('erc1155', 'erc721'):
        raise ValueError('unknown standard')
    report = Report()
    def add(target, check, severity, message):
        report.findings.append(Finding(show(target), check, severity, message))
    count = uri.count('{id}')
    if not count:
        if standard == 'erc1155':
            add('uri', 'no-id', 'error', 'the uri has no {id}, so every token ID gets this same URI')
        else:
            add('uri', 'no-id', 'info', 'the uri has no {id}; ERC-721 defines no {id} substitution')
    for variant in template.variants(uri):
        add('uri', 'id-case', 'warning', 'the uri has %s; only the exact lower-case {id} is substituted' % json.dumps(variant))
    if count > 1:
        add('uri', 'id-twice', 'warning', '{id} appears %d times; each one is substituted' % count)
    if count and standard == 'erc721':
        add('uri', 'erc721-id', 'info', 'ERC-721 defines no {id} substitution; this tool still maps files with the ERC-1155 rule')
    name = template.segment(uri)
    pattern = template.pattern(name)
    if pattern is None:
        add('uri', 'files-skipped', 'info', 'the last path segment of the uri has no {id}, so file names cannot be built; DIR was not checked')
    valid = []
    seen = {}
    for text in ids.lines(ids_text):
        try:
            n = ids.parse_id(text)
        except ids.IdError as error:
            add(text, error.check_id, 'error', error.message)
            continue
        if n in seen:
            add(text, 'id-duplicate', 'warning', 'same token ID as %s; checked once' % show(seen[n]))
        else:
            seen[n] = text
            valid.append ( (text, n) )
            add(text, 'hex', 'info', ids.hex64(n))
    expected = set()
    for text, n in valid:
        filename = template.substitute(name, n) if pattern else None
        present = filename in files if filename is not None else None
        report.rows.append(Row(text, filename, present))
        if filename is not None:
            expected.add(filename)
            if not present:
                add(text, 'missing', 'error', 'no file named ' + show(filename))
    if pattern:
        by_id = {n: (index, text) for index, (text, n) in enumerate(valid)}
        for filename in sorted(files):
            if filename in expected:
                continue
            match = pattern.fullmatch(filename)
            best = None
            if match:
                for n, reason in ids.spellings(match.group(1)):
                    entry = by_id.get(n)
                    if entry is not None and (best is None or entry[0] < best[0]):
                        best = (entry[0], entry[1], reason)
            if best is not None:
                add(filename, 'near-name', 'warning', 'file for token %s is spelled with %s; the standard requires 64 lower-case hex characters, no 0x' % (show(best[1]), best[2]))
            else:
                add(filename, 'orphan', 'warning', 'no listed token ID maps to this file')
        for (text, n), row in zip(valid, report.rows):
            if not row.present:
                continue
            # One file at a time: its bytes are read here and dropped after its checks.
            try:
                data = files[row.file]
            except OSError:
                add(row.file, 'unreadable', 'error', 'the file is listed in DIR but cannot be read')
                continue
            _metadata(report, row.file, data, n, standard)
    return report
