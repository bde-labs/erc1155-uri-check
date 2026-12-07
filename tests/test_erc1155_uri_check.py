"""Closed test list for erc1155_uri_check. Every input is built in memory; no file is written."""
import io
import os
import tempfile
import json
import random
import unittest

from erc1155_uri_check.checks import check_collection
from erc1155_uri_check.cli import FOOTER, MAX_FILES, USAGE, TooManyFiles, list_dir, main, read_dir_file, render
from erc1155_uri_check.ids import IdError, hex64, parse_id
from erc1155_uri_check.metadata import JsonProblem, load_json
from erc1155_uri_check.template import substitute

URI = "https://example.invalid/meta/{id}.json"
H = "000000000000000000000000000000000000000000000000000000000004cce0"
NAME = H + ".json"
SPELLING = "the standard requires 64 lower-case hex characters, no 0x"

# The ERC-1155 example metadata file, as the EIP prints it (the \/ escapes are valid JSON).
EIP_EXAMPLE = (
    '{\n\t"name": "Asset Name",\n\t"description": "Lorem ipsum...",\n'
    '\t"image": "https:\\/\\/s3.amazonaws.com\\/your-bucket\\/images\\/{id}.png",\n'
    '\t"properties": {\n\t\t"simple_property": "example value",\n'
    '\t\t"rich_property": {\n\t\t\t"name": "Name",\n\t\t\t"value": "123",\n'
    '\t\t\t"display_value": "123 Example Value",\n\t\t\t"class": "emphasis",\n'
    '\t\t\t"css": {\n\t\t\t\t"color": "#ffffff",\n\t\t\t\t"font-weight": "bold",\n'
    '\t\t\t\t"text-decoration": "underline"\n\t\t\t}\n\t\t},\n'
    '\t\t"array_property": {\n\t\t\t"name": "Name",\n\t\t\t"value": [1,2,3,4],\n'
    '\t\t\t"class": "emphasis"\n\t\t}\n\t}\n}\n'
)

# The start of the EIP's second JSON Schema block (the one with localization), copied as text.
# This test exists because the standard's own text has the flaw: a comma before "}" on line 7.
EIP_SCHEMA_LOCALIZATION_HEAD = (
    '{\n    "title": "Token Metadata",\n    "type": "object",\n    "properties": {\n'
    '        "name": {\n            "type": "string",\n'
    '            "description": "Identifies the asset to which this token represents",\n'
    '        },\n'
)

# The EIP's first JSON Schema block, shortened to its structure (same keys and nesting).
EIP_SCHEMA_FIRST = (
    '{\n    "title": "Token Metadata",\n    "type": "object",\n    "properties": {\n'
    '        "name": {"type": "string", "description": "Identifies the asset"},\n'
    '        "decimals": {"type": "integer", "description": "Decimal places"},\n'
    '        "description": {"type": "string", "description": "Describes the asset"},\n'
    '        "image": {"type": "string", "description": "A URI to an image"},\n'
    '        "properties": {"type": "object", "description": "Arbitrary properties"}\n'
    '    }\n}\n'
)


def lines(uri=URI, ids="314592\n", files=None, standard="erc1155"):
    """The finding lines of a report, without the table and footer."""
    report = check_collection(uri, ids, files if files is not None else {}, standard)
    return ["%s %s %s: %s" % (f.target, f.check_id, f.severity, f.message) for f in report.findings]


def meta(**fields):
    return json.dumps(fields).encode()


def schema(document, standard="erc1155"):
    """Findings for one present file for token 314592, after the hex info line."""
    data = document if isinstance(document, bytes) else document.encode()
    return lines(files={NAME: data}, standard=standard)[1:]


class FakeEntry:
    def __init__(self, name, regular=True):
        self.name = name
        self.path = "d/" + name
        self.regular = regular

    def is_file(self, follow_symlinks=True):
        return self.regular and not follow_symlinks


class FakeScan:
    """Stands in for os.scandir. Yields entries; holds no file content."""

    def __init__(self, entries):
        self.entries = entries

    def __call__(self, path):
        return self

    def __enter__(self):
        return iter(self.entries)

    def __exit__(self, *exc):
        return False


def close_later(test, files):
    """Releases a DirFiles folder descriptor when the test ends."""
    test.addCleanup(getattr(files, "close", lambda: None))


class RecordingReader:
    """Stands in for read_file. Records each path it reads."""

    def __init__(self, contents):
        self.contents = contents
        self.calls = []

    def __call__(self, path):
        self.calls.append(path)
        name = path[2:]
        if name not in self.contents:
            raise OSError(path)
        return self.contents[name]


class Substitution(unittest.TestCase):
    def test_hex_eip_example(self):
        self.assertEqual(hex64(parse_id("314592")), H)

    def test_hex_zero(self):
        self.assertEqual(hex64(parse_id("0")), "0" * 64)

    def test_hex_max(self):
        self.assertEqual(hex64(parse_id(str(2 ** 256 - 1))), "f" * 64)

    def test_id_range(self):
        for text in (str(2 ** 256), "0x1" + "0" * 64):
            with self.assertRaises(IdError) as caught:
                parse_id(text)
            self.assertEqual(caught.exception.check_id, "id-range")
        self.assertEqual(lines(ids=str(2 ** 256) + "\n"), [
            str(2 ** 256) + " id-range error: token IDs are uint256 (0 to 2^256 - 1); this is 2^256 or more"])

    def test_hex_and_decimal_same(self):
        self.assertEqual(parse_id("0x4CCE0"), 314592)
        self.assertEqual(parse_id("0x4cce0"), parse_id("314592"))

    def test_substitute_template(self):
        self.assertEqual(substitute(URI, 314592), "https://example.invalid/meta/" + H + ".json")

    def test_id_format(self):
        for text in ("12abc", "-1", "0x", "0X1F", "1.0", "1e3", "4cce0", "0x 1", "1" * 101):
            with self.assertRaises(IdError) as caught:
                parse_id(text)
            self.assertEqual(caught.exception.check_id, "id-format")
        self.assertEqual(lines(ids="12abc\n"), [
            "12abc id-format error: not a token ID; write decimal digits or 0x hex, at most 100 characters"])


class Ids(unittest.TestCase):
    def test_hex_info_for_each_id(self):
        self.assertEqual(lines(uri="https://example.invalid/meta.json", ids="1\n0x10\n")[2:], [
            "1 hex info: " + "0" * 63 + "1",
            "0x10 hex info: " + "0" * 62 + "10"])

    def test_comments_blank_lines_and_spaces(self):
        found = lines(ids="# made-up IDs\n\n  314592 \t\r\n")
        self.assertEqual(found[0], "314592 hex info: " + H)
        self.assertEqual(len(found), 2)

    def test_id_duplicate(self):
        self.assertEqual(lines(ids="314592\n0x4CCE0\n", files={NAME: b"{}"}), [
            "314592 hex info: " + H,
            "0x4CCE0 id-duplicate warning: same token ID as 314592; checked once"])


class Templates(unittest.TestCase):
    def test_template_clean(self):
        self.assertEqual(lines(uri="https://example.invalid/{id}.json", files={NAME: b"{}"}),
                         ["314592 hex info: " + H])

    def test_no_id_erc1155(self):
        self.assertEqual(lines(uri="https://example.invalid/meta.json")[:2], [
            "uri no-id error: the uri has no {id}, so every token ID gets this same URI",
            "uri files-skipped info: the last path segment of the uri has no {id}, so file names cannot be built;"
            " DIR was not checked"])

    def test_no_id_erc721(self):
        found = lines(uri="https://example.invalid/meta.json", standard="erc721")
        self.assertEqual(found[0], "uri no-id info: the uri has no {id}; ERC-721 defines no {id} substitution")
        self.assertFalse(check_collection("https://example.invalid/meta.json", "1\n", {}, "erc721").has_error)

    def test_id_case(self):
        found = lines(uri="https://example.invalid/{ID}/{Id}/%7Bid%7D/{ID}.json")
        self.assertEqual(found[:4], [
            "uri no-id error: the uri has no {id}, so every token ID gets this same URI",
            'uri id-case warning: the uri has "{ID}"; only the exact lower-case {id} is substituted',
            'uri id-case warning: the uri has "{Id}"; only the exact lower-case {id} is substituted',
            'uri id-case warning: the uri has "%7Bid%7D"; only the exact lower-case {id} is substituted'])

    def test_id_twice(self):
        found = lines(uri="https://example.invalid/{id}/{id}.json", files={NAME: b"{}"})
        self.assertEqual(found, ["uri id-twice warning: {id} appears 2 times; each one is substituted",
                                 "314592 hex info: " + H])

    def test_unknown_standard_raises(self):
        with self.assertRaises(ValueError):
            check_collection(URI, "1\n", {}, "erc20")

    def test_erc721_with_id(self):
        self.assertEqual(lines(files={NAME: b"{}"}, standard="erc721")[0],
                         "uri erc721-id info: ERC-721 defines no {id} substitution;"
                         " this tool still maps files with the ERC-1155 rule")


class FileNames(unittest.TestCase):
    def test_exact_file_present(self):
        report = check_collection(URI, "314592\n", {NAME: b"{}"})
        self.assertEqual(lines(files={NAME: b"{}"}), ["314592 hex info: " + H])
        self.assertEqual([(r.id_text, r.file, r.present) for r in report.rows], [("314592", NAME, True)])

    def test_no_padding(self):
        self.assertEqual(lines(files={"4cce0.json": b"{}"})[1:], [
            "314592 missing error: no file named " + NAME,
            "4cce0.json near-name warning: file for token 314592 is spelled with no zero padding; " + SPELLING])

    def test_0x_prefix(self):
        self.assertEqual(lines(files={NAME: b"{}", "0x4cce0.json": b"{}"})[1:], [
            "0x4cce0.json near-name warning: file for token 314592 is spelled with a 0x prefix; " + SPELLING])

    def test_upper_case(self):
        upper = H.upper() + ".json"
        self.assertEqual(lines(files={upper: b"{}"})[2:], [
            upper + " near-name warning: file for token 314592 is spelled with upper-case hex; " + SPELLING])

    def test_decimal(self):
        self.assertEqual(lines(files={"314592.json": b"{}"})[2:], [
            "314592.json near-name warning: file for token 314592 is spelled with decimal digits; " + SPELLING])

    def test_orphan(self):
        self.assertEqual(lines(files={NAME: b"{}", "notes.json": b"{}", "readme.txt": b""})[1:], [
            "notes.json orphan warning: no listed token ID maps to this file",
            "readme.txt orphan warning: no listed token ID maps to this file"])

    def test_near_name_first_listed_id(self):
        found = lines(ids="16\n10\n", files={"10.json": b"{}"})
        self.assertEqual(found[-1], "10.json near-name warning: file for token 16 is spelled with no zero padding; "
                         + SPELLING)
        found = lines(ids="10\n16\n", files={"10.json": b"{}"})
        self.assertEqual(found[-1], "10.json near-name warning: file for token 10 is spelled with decimal digits; "
                         + SPELLING)

    def test_files_skipped(self):
        report = check_collection("https://example.invalid/{id}/meta.json", "1\n", {"notes.json": b"{}"})
        self.assertEqual([f.check_id for f in report.findings], ["files-skipped", "hex"])
        self.assertEqual([(r.file, r.present) for r in report.rows], [(None, None)])

    def test_query_and_fragment_cut(self):
        self.assertEqual(lines(uri="https://example.invalid/{id}.json?v=1#top", files={NAME: b"{}"}),
                         ["314592 hex info: " + H])
        self.assertEqual(lines(uri="https://example.invalid/{id}.json?next=a/b", files={NAME: b"{}"}),
                         ["314592 hex info: " + H])

    def test_id_twice_in_name(self):
        found = lines(uri="https://example.invalid/{id}-{id}.json",
                      files={H + "-" + H + ".json": b"{}", "4cce0-4cce0.json": b"{}", H + "-1.json": b"{}"})
        self.assertEqual(found[2:], [
            H + "-1.json orphan warning: no listed token ID maps to this file",
            "4cce0-4cce0.json near-name warning: file for token 314592 is spelled with no zero padding; " + SPELLING])


class Schema(unittest.TestCase):
    def test_eip_example_file(self):
        self.assertEqual(schema(EIP_EXAMPLE), [
            NAME + ' substituted info: image becomes "https://s3.amazonaws.com/your-bucket/images/' + H + '.png"'])

    def test_decimals_string(self):
        self.assertEqual(schema(meta(decimals="18")), [
            NAME + ' type error: "decimals" must be an integer; a float, a string or a boolean is not'])

    def test_decimals_float_and_bool(self):
        self.assertEqual(len(schema(b'{"decimals": 18.0}')), 1)
        self.assertEqual(len(schema(b'{"decimals": true}')), 1)
        self.assertEqual(schema(b'{"decimals": 18}'), [])

    def test_name_not_string(self):
        self.assertEqual(schema(meta(name=5)), [NAME + ' type error: "name" must be a string'])

    def test_description_and_image_not_string(self):
        self.assertEqual(schema(b'{"description": null, "image": ["x"]}'), [
            NAME + ' type error: "description" must be a string',
            NAME + ' type error: "image" must be a string'])

    def test_properties_list(self):
        self.assertEqual(schema(meta(properties=[1])), [NAME + ' type error: "properties" must be an object'])

    def test_trailing_comma(self):
        self.assertEqual(schema('{\n  "name": "x",\n}\n'), [
            NAME + ' json error: not valid JSON: trailing comma before "}" (line 2, column 14)'])

    def test_comma_inside_string_is_not_trailing(self):
        self.assertEqual(schema('{"name": "a,}" "b"}'), [NAME + " json error: not valid JSON (line 1, column 16)"])
        self.assertEqual(schema('{"name": "a,}\\",]"}'), [])

    def test_trailing_comma_in_array(self):
        self.assertEqual(schema('{"properties": {"v": [1, 2,\n ]}}'), [
            NAME + ' json error: not valid JSON: trailing comma before "]" (line 1, column 27)'])

    def test_invalid_json_position(self):
        self.assertEqual(schema('{"name": "x"'), [NAME + " json error: not valid JSON (line 1, column 13)"])

    def test_localization_missing_locales(self):
        doc = meta(localization={"uri": "https://example.invalid/{locale}.json", "default": "en"})
        self.assertEqual(schema(doc), [NAME + ' localization error: "localization" lacks "locales"'])

    def test_localization_uri_without_locale(self):
        doc = meta(localization={"uri": "https://example.invalid/en.json", "default": "en", "locales": ["en"]})
        self.assertEqual(schema(doc), [
            NAME + ' localization warning: "localization.uri" has no {locale}; the standard says it should'])

    def test_localization_default_not_in_locales(self):
        doc = meta(localization={"uri": "https://example.invalid/{locale}.json", "default": "en", "locales": ["fr"]})
        self.assertEqual(schema(doc), [
            NAME + ' localization warning: "localization.default" is "en", which is not in "localization.locales"'])

    def test_localization_wrong_types(self):
        self.assertEqual(schema(meta(localization="en")), [NAME + ' localization error: "localization" must be an object'])
        self.assertEqual(schema(meta(localization={"uri": 1, "default": 2, "locales": "en"})), [
            NAME + ' localization error: "localization.uri" must be a string',
            NAME + ' localization error: "localization.default" must be a string',
            NAME + ' localization error: "localization.locales" must be a list of strings'])

    def test_localization_eip_sample(self):
        doc = meta(name="Advertising Space", localization={
            "uri": "ipfs://QmWS1VAdMD353A6SDk9wNyvkT14kyCiZrNDYAad4w1tKqT/{locale}.json",
            "default": "en", "locales": ["en", "es", "fr"]})
        self.assertEqual(schema(doc), [])

    def test_field_unknown(self):
        self.assertEqual(schema(meta(name="x", attributes=[])), [
            NAME + ' field-unknown info: "attributes" is not a field of the standard\'s schema; allowed'])

    def test_erc721_fields(self):
        doc = meta(name="x {id}", decimals=0, properties={}, localization={
            "uri": "https://example.invalid/{locale}.json", "default": "en", "locales": ["en"]})
        self.assertEqual(schema(doc, "erc721")[1:], [
            NAME + ' erc1155-field info: "decimals" is an ERC-1155 field; the ERC-721 schema has only name,'
            ' description and image',
            NAME + ' erc1155-field info: "properties" is an ERC-1155 field; the ERC-721 schema has only name,'
            ' description and image',
            NAME + ' erc1155-field info: "localization" is an ERC-1155 field; the ERC-721 schema has only name,'
            ' description and image'])

    def test_erc721_skips_erc1155_type_checks(self):
        # Valid ERC-721 metadata with ERC-1155 fields of other types is not an error in erc721 mode.
        prefix = NAME + ' erc1155-field info: '
        tail = ' is an ERC-1155 field; the ERC-721 schema has only name, description and image'
        self.assertEqual(schema(b'{"name": "x", "properties": []}', "erc721")[1:],
                         [prefix + '"properties"' + tail])
        self.assertEqual(schema(b'{"decimals": "18"}', "erc721")[1:], [prefix + '"decimals"' + tail])
        self.assertEqual(schema(b'{"decimals": 18.0}', "erc721")[1:], [prefix + '"decimals"' + tail])
        self.assertFalse(check_collection(URI, "314592\n", {NAME: b'{"properties": []}'}, "erc721").has_error)

    def test_erc721_skips_localization_checks(self):
        prefix = NAME + ' erc1155-field info: '
        tail = ' is an ERC-1155 field; the ERC-721 schema has only name, description and image'
        for doc in (meta(localization="en"), meta(localization={}),
                    meta(localization={"uri": 1, "default": 2, "locales": "en"}),
                    meta(localization={"uri": "https://example.invalid/en.json", "default": "en", "locales": ["fr"]})):
            self.assertEqual(schema(doc, "erc721")[1:], [prefix + '"localization"' + tail])

    def test_erc721_still_checks_shared_fields(self):
        self.assertEqual(schema(b'{"name": 5, "description": null, "image": [], "properties": 1}', "erc721")[1:], [
            NAME + ' type error: "name" must be a string',
            NAME + ' type error: "description" must be a string',
            NAME + ' type error: "image" must be a string',
            NAME + ' erc1155-field info: "properties" is an ERC-1155 field; the ERC-721 schema has only name,'
            ' description and image'])

    def test_erc1155_mode_still_checks_types(self):
        self.assertEqual(schema(b'{"properties": []}'), [NAME + ' type error: "properties" must be an object'])
        self.assertEqual(schema(meta(localization="en")),
                         [NAME + ' localization error: "localization" must be an object'])

    def test_substituted_paths(self):
        doc = meta(name="Item {id}", properties={"links": ["a", "https://example.invalid/{id}/{id}"]})
        self.assertEqual(schema(doc), [
            NAME + ' substituted info: name becomes "Item ' + H + '"',
            NAME + ' substituted info: properties.links[1] becomes "https://example.invalid/' + H + "/" + H + '"'])

    def test_top_level_not_object(self):
        self.assertEqual(schema(b"[]"), [NAME + " json error: top level must be an object"])

    def test_strict_json_refusals(self):
        self.assertEqual(schema(b'{"name": "a", "name": "b"}'), [NAME + ' json error: duplicate key "name"'])
        self.assertEqual(schema(b'{"decimals": NaN}'), [NAME + " json error: NaN and Infinity are not JSON"])
        self.assertEqual(schema(b'{"decimals": ' + b"1" * 101 + b"}"),
                         [NAME + " json error: integer longer than 100 digits"])
        self.assertEqual(schema(b'{"name": "\xff"}'), [NAME + " json error: not UTF-8"])
        self.assertEqual(schema(b" " * 1000001), [NAME + " json error: larger than 1000000 bytes"])
        self.assertEqual(schema(b"[" * 100000), [NAME + " json error: nested too deep"])
        self.assertEqual(schema(b"[" * 65 + b"]" * 65), [NAME + " json error: nested too deep"])
        self.assertEqual(schema(b'{"a":' * 65 + b"1" + b"}" * 65), [NAME + " json error: nested too deep"])
        self.assertEqual(schema(b'{"a": "\\\\"' + b"[" * 65), [NAME + " json error: nested too deep"])
        self.assertEqual(schema(b'{"name": "' + b"[" * 200 + b'"}'), [])
        self.assertEqual(schema(b'"' + b"[" * 200), [NAME + " json error: not valid JSON (line 1, column 1)"])


class EipBlocks(unittest.TestCase):
    def test_eip_localization_schema_block_fails(self):
        text = EIP_SCHEMA_LOCALIZATION_HEAD + '        "decimals": {"type": "integer"}\n    }\n}\n'
        with self.assertRaises(JsonProblem) as caught:
            load_json(text.encode())
        self.assertEqual(caught.exception.message, 'not valid JSON: trailing comma before "}" (line 7, column 81)')

    def test_eip_first_schema_block_parses(self):
        self.assertEqual(sorted(load_json(EIP_SCHEMA_FIRST.encode())), ["properties", "title", "type"])


class Fuzz(unittest.TestCase):
    def test_fuzz_fails_closed(self):
        rng = random.Random(1155)
        alphabet = '{}[],:"\\ 0123456789aex-.ntfulsNI\n\t'
        for _ in range(3000):
            text = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 12)))
            try:
                load_json(text.encode())
            except JsonProblem:
                pass
            try:
                n = parse_id(text)
                self.assertTrue(0 <= n < 2 ** 256)
            except IdError as error:
                self.assertIn(error.check_id, ("id-format", "id-range"))
            check_collection("https://example.invalid/{id}.json", text, {text + ".json": text.encode()})


class LazyFiles(unittest.TestCase):
    def test_list_dir_reads_no_content(self):
        reader = RecordingReader({NAME: b"{}", "notes.json": b"{}"})
        files = list_dir("d", FakeScan([FakeEntry(NAME), FakeEntry("notes.json"), FakeEntry("sub", False)]), reader)
        self.assertEqual(sorted(files), [NAME, "notes.json"])
        self.assertIn(NAME, files)
        self.assertNotIn("sub", files)
        self.assertEqual(len(files), 2)
        self.assertEqual(reader.calls, [])
        # No cache: each lookup reads the file again, so DirFiles never holds file content.
        self.assertEqual((files[NAME], files[NAME]), (b"{}", b"{}"))
        self.assertEqual(reader.calls, ["d/" + NAME, "d/" + NAME])

    def test_too_many_files_before_any_read(self):
        reader = RecordingReader({})
        entries = [FakeEntry("%05d.json" % i) for i in range(MAX_FILES + 1)]
        with self.assertRaises(TooManyFiles):
            list_dir("d", FakeScan(entries), reader)
        self.assertEqual(reader.calls, [])

    def test_exactly_max_files_allowed(self):
        files = list_dir("d", FakeScan([FakeEntry("%05d.json" % i) for i in range(MAX_FILES)]), RecordingReader({}))
        self.assertEqual(len(files), MAX_FILES)

    def test_only_expected_files_are_read_once_each(self):
        other = "000000000000000000000000000000000000000000000000000000000000002a.json"
        contents = {NAME: b"{}", other: b"{}", "notes.json": b"{}", "4cce0.json": b"{}"}
        reader = RecordingReader(contents)
        files = list_dir("d", FakeScan([FakeEntry(name) for name in contents]), reader)
        report = check_collection(URI, "314592\n42\n", files)
        self.assertFalse(report.has_error)
        self.assertEqual(reader.calls, ["d/" + NAME, "d/" + other])

    def test_too_many_files_cli_reads_nothing(self):
        reader = RecordingReader({})
        entries = [FakeEntry("%05d.json" % i) for i in range(MAX_FILES + 1)]
        out, err = io.StringIO(), io.StringIO()
        code = main(["--uri", URI, "--ids", "ids.txt", "d"], out, err, lambda path: b"1\n",
                    lambda path: list_dir(path, FakeScan(entries), reader))
        self.assertEqual((code, out.getvalue(), err.getvalue()), (2, "", "error: d has more than 10000 files\n"))
        self.assertEqual(reader.calls, [])

    def test_unreadable_file(self):
        reader = RecordingReader({})
        files = list_dir("d", FakeScan([FakeEntry(NAME)]), reader)
        self.assertEqual(lines(files=files)[1:], [
            NAME + " unreadable error: the file is listed in DIR but cannot be read"])


class NoFollowRead(unittest.TestCase):
    """A listed name swapped for a link or a FIFO after the scan is unreadable, never followed."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = os.path.join(self.tmp.name, "d")
        os.mkdir(self.dir)
        self.outside = os.path.join(self.tmp.name, "outside.json")
        with open(self.outside, "wb") as stream:
            stream.write(b'{"name": "outside"}')
        self.path = os.path.join(self.dir, NAME)
        with open(self.path, "wb") as stream:
            stream.write(b"{}")

    def tearDown(self):
        self.tmp.cleanup()

    def test_regular_file_is_read(self):
        files = list_dir(self.dir)
        close_later(self, files)
        self.assertEqual(files[NAME], b"{}")

    def test_symlink_swapped_in_after_scan_is_not_followed(self):
        if not hasattr(os, "O_NOFOLLOW"):
            self.skipTest("no O_NOFOLLOW on this platform")
        files = list_dir(self.dir)
        close_later(self, files)
        os.remove(self.path)
        os.symlink(self.outside, self.path)
        with self.assertRaises(OSError):
            files[NAME]
        self.assertEqual(lines(files=files)[1:], [
            NAME + " unreadable error: the file is listed in DIR but cannot be read"])

    def test_fifo_swapped_in_after_scan_is_refused_without_blocking(self):
        if not hasattr(os, "mkfifo"):
            self.skipTest("no FIFOs on this platform")
        files = list_dir(self.dir)
        close_later(self, files)
        os.remove(self.path)
        os.mkfifo(self.path)
        with self.assertRaises(OSError):
            read_dir_file(self.path)
        with self.assertRaises(OSError):
            files[NAME]


# The tool anchors reads to DIR only where the platform can open relative to a folder descriptor.
ANCHORED = os.open in os.supports_dir_fd and os.scandir in os.supports_fd


class AnchoredDir(unittest.TestCase):
    """Lazy reads stay in the scanned folder even if DIR is renamed or replaced after the scan."""

    def setUp(self):
        if not ANCHORED:
            self.skipTest("no dir_fd support on this platform")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = os.path.join(self.tmp.name, "d")
        os.mkdir(self.dir)
        with open(os.path.join(self.dir, NAME), "wb") as stream:
            stream.write(b"{}")
        self.other = os.path.join(self.tmp.name, "other")
        os.mkdir(self.other)
        with open(os.path.join(self.other, NAME), "wb") as stream:
            stream.write(b'{"name": "other"}')

    def scan(self, path):
        files = list_dir(path)
        close_later(self, files)
        return files

    def test_dir_swapped_for_link_after_scan_reads_scanned_folder(self):
        files = self.scan(self.dir)
        os.rename(self.dir, self.dir + ".old")
        os.symlink(self.other, self.dir)
        self.assertEqual(files[NAME], b"{}")

    def test_dir_replaced_by_folder_after_scan_reads_scanned_folder(self):
        files = self.scan(self.dir)
        os.rename(self.dir, self.dir + ".old")
        os.rename(self.other, self.dir)
        self.assertEqual(files[NAME], b"{}")

    def test_parent_replaced_after_scan_reads_scanned_folder(self):
        parent = os.path.join(self.tmp.name, "p")
        os.mkdir(parent)
        os.rename(self.dir, os.path.join(parent, "d"))
        files = self.scan(os.path.join(parent, "d"))
        os.rename(parent, parent + ".old")
        os.mkdir(parent)
        os.rename(self.other, os.path.join(parent, "d"))
        self.assertEqual(files[NAME], b"{}")

    def test_link_given_as_dir_is_still_scanned(self):
        link = os.path.join(self.tmp.name, "link")
        os.symlink(self.dir, link)
        files = self.scan(link)
        self.assertEqual((sorted(files), files[NAME]), ([NAME], b"{}"))

    def test_main_closes_the_dir_descriptor(self):
        made = []

        def lister(path):
            made.append(list_dir(path))
            return made[-1]

        out, err = io.StringIO(), io.StringIO()
        code = main(["--uri", URI, "--ids", "ids.txt", self.dir], out, err, lambda path: b"314592\n", lister)
        self.assertEqual((code, err.getvalue()), (0, ""))
        self.assertIsNone(made[0]._dir_fd)

    def test_too_many_files_closes_the_dir_descriptor(self):
        opened = []

        def opener(path):
            opened.append(os.open(path, os.O_RDONLY))
            return opened[-1]

        entries = [FakeEntry("%05d.json" % i) for i in range(MAX_FILES + 1)]
        with self.assertRaises(TooManyFiles):
            list_dir(self.dir, FakeScan(entries), RecordingReader({}), opener)
        with self.assertRaises(OSError):
            os.fstat(opened[0])


class Cli(unittest.TestCase):
    def run_main(self, argv, files=None, ids=b"314592\n"):
        def reader(path):
            if path == "ids.txt" and ids is not None:
                return ids
            raise OSError(path)

        def lister(path):
            if files is None:
                raise OSError(path)
            return files

        out, err = io.StringIO(), io.StringIO()
        code = main(argv, out, err, reader, lister)
        return code, out.getvalue(), err.getvalue()

    def usage(self, argv, message):
        self.assertEqual(self.run_main(argv, {}), (2, "", USAGE + "error: " + message + "\n"))

    def test_cli_help(self):
        self.assertEqual(self.run_main(["--help"]), (0, USAGE, ""))
        self.assertEqual(self.run_main(["--uri", URI, "-h"]), (0, USAGE, ""))

    def test_cli_unknown_option(self):
        self.usage(["--json", "--uri", URI, "--ids", "ids.txt", "d"], "unknown option --json")
        self.usage(["--uri=" + URI, "--ids", "ids.txt", "d"], "unknown option --uri=" + URI)

    def test_cli_required_options(self):
        self.usage(["--ids", "ids.txt", "d"], "--uri is required")
        self.usage(["--uri", URI, "d"], "--ids is required")
        self.usage(["--uri", URI, "--ids", "ids.txt"], "no DIR given")
        self.usage(["--uri", URI, "--ids", "ids.txt", "d", "e"], "more than one DIR given")

    def test_cli_option_errors(self):
        self.usage(["--uri", URI, "--uri", URI], "--uri given twice")
        self.usage(["--uri"], "--uri needs a value")
        self.usage(["--uri", URI, "--ids", "ids.txt", "--ids", "x", "d"], "--ids given twice")
        self.usage(["--uri", URI, "--uri"], "--uri given twice")
        self.usage(["--uri", URI, "--standard"], "--standard needs a value")
        self.usage(["--standard", "erc20", "--uri", URI, "--ids", "ids.txt", "d"], "--standard must be erc1155 or erc721")

    def test_cli_ids_file_errors(self):
        argv = ["--uri", URI, "--ids", "ids.txt", "d"]
        self.assertEqual(self.run_main(argv, {}, None), (2, "", "error: cannot read ids.txt\n"))
        self.assertEqual(self.run_main(argv, {}, b"# none\n\n"), (2, "", "error: ids.txt has no token IDs\n"))
        self.assertEqual(self.run_main(argv, {}, b"\xff\n"), (2, "", "error: ids.txt is not UTF-8\n"))
        self.assertEqual(self.run_main(argv, {}, b"1\n" * 500001),
                         (2, "", "error: ids.txt is larger than 1000000 bytes\n"))

    def test_cli_unreadable_dir(self):
        self.assertEqual(self.run_main(["--uri", URI, "--ids", "ids.txt", "my dir"]),
                         (2, "", 'error: cannot read directory "my dir"\n'))

    def test_cli_too_many_files(self):
        def lister(path):
            raise TooManyFiles()

        out, err = io.StringIO(), io.StringIO()
        code = main(["--uri", URI, "--ids", "ids.txt", "d"], out, err, lambda path: b"1\n", lister)
        self.assertEqual((code, out.getvalue(), err.getvalue()), (2, "", "error: d has more than 10000 files\n"))

    def test_cli_exit_codes(self):
        argv = ["--uri", URI, "--ids", "ids.txt", "d"]
        self.assertEqual(self.run_main(argv, {NAME: b"{}"})[0], 0)
        self.assertEqual(self.run_main(argv, {NAME: b"{}", "4cce0.json": b"{}"})[0], 0)
        self.assertEqual(self.run_main(argv, {})[0], 1)
        self.assertEqual(self.run_main(["--standard", "erc721", "--uri", "https://example.invalid/m.json",
                                        "--ids", "ids.txt", "d"], {})[0], 0)

    def test_render_table_and_footer(self):
        code, out, err = self.run_main(["--uri", URI, "--ids", "ids.txt", "d"], {NAME: b"{}"})
        self.assertEqual(out, "314592 hex info: " + H + "\ntable: id file present\ntable: 314592 " + NAME
                         + " yes\n" + FOOTER)
        report = check_collection("https://example.invalid/m.json", "1\n", {})
        self.assertTrue(render(report).endswith("table: 1 - -\n" + FOOTER))

    def test_show_quotes_odd_names(self):
        found = lines(files={NAME: b"{}", "my notes.json": b"{}", "caf\u00e9.json": b"{}"})
        self.assertEqual(found[1:], [
            '"caf\\u00e9.json" orphan warning: no listed token ID maps to this file',
            '"my notes.json" orphan warning: no listed token ID maps to this file'])

    def test_near_name_preserves_input_order_and_scales_linearly(self):
        hex_first = lines(ids="16\n10\n", files={"10.json": b"{}"})
        self.assertIn(
            "10.json near-name warning: file for token 16 is spelled with no zero padding;"
            " the standard requires 64 lower-case hex characters, no 0x",
            hex_first,
        )
        dec_first = lines(ids="10\n16\n", files={"10.json": b"{}"})
        self.assertIn(
            "10.json near-name warning: file for token 10 is spelled with decimal digits;"
            " the standard requires 64 lower-case hex characters, no 0x",
            dec_first,
        )
        # 64-digit string equal to hex64(16) still matches decimal token 10 when 16 is absent.
        padded = format(16, "064x") + ".json"
        only_ten = lines(ids="10\n", files={padded: b"{}"})
        self.assertIn(
            padded + " near-name warning: file for token 10 is spelled with decimal digits;"
            " the standard requires 64 lower-case hex characters, no 0x",
            only_ten,
        )
        # Large unmatched sets classify in linear time.
        many_ids = "\n".join(str(i) for i in range(2000)) + "\n"
        many_files = {f"{100000 + i}.json": b"{}" for i in range(2000)}
        report = check_collection(URI, many_ids, many_files)
        self.assertEqual(sum(1 for f in report.findings if f.check_id == "orphan"), 2000)


if __name__ == "__main__":
    unittest.main()
