import os
import stat
import sys
from typing import Callable, Dict, Iterator, Mapping, Optional
from . import checks, ids

USAGE = 'usage: python3 -B -m erc1155_uri_check [--standard erc1155|erc721] --uri TEMPLATE --ids IDS.txt DIR\nChecks made-up ERC-1155 token IDs and metadata files offline. Engineering demo on made-up data.\n'
FOOTER = "not checked: whether any URL answers, image contents, the contract's uri() return value, ERC-165, events\n"
MAX_FILES = 10000


class TooManyFiles(Exception):
    pass


def read_file(path) -> bytes:
    with open(path, 'rb') as stream:
        return stream.read(1000001)


# Where the platform can open a file relative to a folder descriptor, DIR is opened
# once and the scan and every lazy read go through that descriptor.
ANCHORED = os.open in os.supports_dir_fd and os.scandir in os.supports_fd


def open_dir(path) -> int:
    """Opens DIR once. A link given as DIR itself is followed here, as before. After
    this, renaming DIR or swapping it (or any folder above it) for a link cannot move
    a lazy read to another folder."""
    return os.open(path, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0) | getattr(os, 'O_CLOEXEC', 0))


def read_dir_file(name, dir_fd=None) -> bytes:
    """Reads one listed DIR file without following a symbolic link at that name.

    With dir_fd, name is opened relative to the DIR descriptor kept from the scan, so
    the read stays in the scanned folder even if DIR is replaced. The scan keeps only
    regular files, but a name can be swapped for a link or a FIFO before the lazy read.
    O_NOFOLLOW refuses a link, O_NONBLOCK keeps a FIFO from blocking the open, and
    fstat refuses anything that is not a regular file. Every refusal is an OSError,
    so the file is reported unreadable."""
    flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0) | getattr(os, 'O_CLOEXEC', 0)
    fd = os.open(name, flags) if dir_fd is None else os.open(name, flags, dir_fd=dir_fd)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError('not a regular file: ' + str(name))
        with os.fdopen(fd, 'rb') as stream:
            fd = None
            return stream.read(1000001)
    finally:
        if fd is not None:
            os.close(fd)


class DirFiles(Mapping[str, bytes]):
    """The regular files of one folder. The names are known; a file's bytes are read only when it is looked up.

    With dir_fd, each key is read as read(name, dir_fd); without it, as read(path).
    close() releases the folder descriptor."""

    def __init__(self, paths: Dict[str, str], read: Callable[..., bytes], dir_fd: Optional[int] = None):
        self._paths = paths
        self._read = read
        self._dir_fd = dir_fd

    def __getitem__(self, name: str) -> bytes:
        path = self._paths[name]
        if self._dir_fd is None:
            return self._read(path)
        return self._read(path, self._dir_fd)

    def __contains__(self, name) -> bool:
        return name in self._paths

    def __iter__(self) -> Iterator[str]:
        return iter(self._paths)

    def __len__(self) -> int:
        return len(self._paths)

    def close(self) -> None:
        if self._dir_fd is not None:
            os.close(self._dir_fd)
            self._dir_fd = None


def list_dir(path, scan=os.scandir, read=read_dir_file, opener=None) -> DirFiles:
    """Scans names only. No file content is read here, so the file limit fires before any file is opened.

    opener(path) returns a folder descriptor; the scan and the later reads use it.
    By default DIR is opened once where the platform supports it."""
    if opener is None and ANCHORED and scan is os.scandir:
        opener = open_dir
    dir_fd = opener(path) if opener is not None else None
    try:
        paths = {}
        with scan(path if dir_fd is None else dir_fd) as entries:
            for entry in entries:
                if entry.is_file(follow_symlinks=False):
                    if len(paths) >= MAX_FILES:
                        raise TooManyFiles()
                    paths[entry.name] = entry.path if dir_fd is None else entry.name
    except BaseException:
        if dir_fd is not None:
            os.close(dir_fd)
        raise
    return DirFiles(paths, read, dir_fd)


def render(report) -> str:
    output = ['%s %s %s: %s\n' % (f.target, f.check_id, f.severity, f.message) for f in report.findings]
    output.append('table: id file present\n')
    for row in report.rows:
        filename = checks.show(row.file) if row.file is not None else '-'
        present = '-' if row.present is None else ('yes' if row.present else 'no')
        output.append('table: %s %s %s\n' % (checks.show(row.id_text), filename, present))
    return ''.join(output) + FOOTER


def main(argv, stdout, stderr, reader=read_file, lister=list_dir) -> int:
    def usage_error(message):
        stderr.write(USAGE + 'error: ' + message + '\n')
        return 2
    def error(message):
        stderr.write('error: ' + message + '\n')
        return 2
    options = {}
    dirs = []
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg in ('-h', '--help'):
            stdout.write(USAGE)
            return 0
        if arg in ('--uri', '--ids', '--standard'):
            if arg in options:
                return usage_error(arg + ' given twice')
            if i + 1 >= len(argv):
                return usage_error(arg + ' needs a value')
            options[arg] = argv[i + 1]
            i += 2
            continue
        if arg.startswith('-'):
            return usage_error('unknown option ' + arg)
        dirs.append(arg)
        i += 1
    standard = options.get('--standard', 'erc1155')
    if standard not in ('erc1155', 'erc721'):
        return usage_error('--standard must be erc1155 or erc721')
    if '--uri' not in options:
        return usage_error('--uri is required')
    if '--ids' not in options:
        return usage_error('--ids is required')
    if not dirs:
        return usage_error('no DIR given')
    if len(dirs) > 1:
        return usage_error('more than one DIR given')
    path = options['--ids']
    try:
        data = reader(path)
    except OSError:
        return error('cannot read ' + checks.show(path))
    if len(data) > 1000000:
        return error(checks.show(path) + ' is larger than 1000000 bytes')
    try:
        text = data.decode('utf-8')
    except UnicodeDecodeError:
        return error(checks.show(path) + ' is not UTF-8')
    if not any(ids.lines(text)):
        return error(checks.show(path) + ' has no token IDs')
    try:
        files = lister(dirs[0])
    except TooManyFiles:
        return error(checks.show(dirs[0]) + ' has more than %d files' % MAX_FILES)
    except OSError:
        return error('cannot read directory ' + checks.show(dirs[0]))
    try:
        report = checks.check_collection(options['--uri'], text, files, standard)
    finally:
        close = getattr(files, 'close', None)
        if close is not None:
            close()
    stdout.write(render(report))
    return 1 if report.has_error else 0


def main_cli() -> int:
    return main(sys.argv[1:], sys.stdout, sys.stderr)
