"""Windows x64 worker. Flat Steamworks SDK 1.46 ABI, never loaded in the GUI/MCP."""
from __future__ import annotations

from contextlib import contextmanager
import ctypes as c
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from urllib.parse import urlsplit


APP = '1158310'
SHA256 = 'f1eb582e607a1e43cdb1654bfb7cb29ad46f6728b3fb89a14f7727e0e8daab69'
SIGNER = 'F1565504FAFD15D14355A5D8D52C2BFF53ED15B3'
BUILDS = ('steam_api64_o.dll', 'steam_api64.dll')
REVISION = ('owner', 'app', 'item', 'title', 'created', 'updated', 'visibility', 'tags', 'children')
GALLERY = ('gallery', 'gallery_names', 'gallery_revision')
INVALID = 2**64 - 1
Ptr, Str, U32, U64, Int, Bool = c.c_void_p, c.c_char_p, c.c_uint32, c.c_uint64, c.c_int32, c.c_bool


class Details(c.Structure):
    _fields_ = [
        ('item', U64), ('result', Int), ('kind', Int), ('creator', U32), ('app', U32),
        ('title', c.c_char * 129), ('description', c.c_char * 8000), ('owner', U64),
        ('created', U32), ('updated', U32), ('added', U32), ('visibility', Int),
        ('banned', Bool), ('accepted', Bool), ('truncated', Bool), ('tags', c.c_char * 1025),
        ('file', U64), ('preview', U64), ('name', c.c_char * 260), ('size', Int),
        ('preview_size', Int), ('url', c.c_char * 256), ('up', U32), ('down', U32),
        ('score', c.c_float), ('num_children', U32),
    ]


class Query(c.Structure):
    _fields_ = [('handle', U64), ('result', Int), ('count', U32), ('total', U32),
                ('cached', Bool), ('cursor', c.c_char * 256)]


class Submission(c.Structure):
    _fields_ = [('result', Int), ('agreement', Bool), ('item', U64)]


class Deletion(c.Structure):
    _fields_ = [('result', Int), ('item', U64)]


class Dependency(c.Structure):
    _fields_ = [('result', Int), ('parent', U64), ('child', U64)]


class Tags(c.Structure):
    _fields_ = [('values', c.POINTER(Str)), ('count', Int)]


def _verify(digest: str, signer: str) -> None:
    if digest != SHA256 or signer != SIGNER:
        raise PermissionError('Unsupported Steamworks build')


def _bind(lib, name, result, *args):
    fn = getattr(lib, name)
    fn.argtypes = args
    fn.restype = result
    return fn


def _load(path: Path):
    if (sys.platform != 'win32' or c.sizeof(Ptr) != 8 or not path.is_absolute()
            or path.name not in BUILDS or not path.is_file() or path.is_symlink()
            or path.stat().st_size > 2**20):
        raise PermissionError('Missing signed Steamworks SDK')
    # Deny replacement or writes between hashing, Authenticode validation and loading.
    kernel = c.WinDLL('kernel32', use_last_error=True)
    open_file = _bind(kernel, 'CreateFileW', Ptr, c.c_wchar_p, U32, U32, Ptr, U32, U32, Ptr)
    handle = open_file(str(path), 0x80000000, 1, None, 3, 0, None)
    if handle in (None, INVALID):
        raise PermissionError('Steamworks DLL unavailable')
    try:
        with path.open('rb') as stream:
            digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        if digest != SHA256:
            raise PermissionError('Unsupported Steamworks build')
        shell = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
        script = ("$ErrorActionPreference='Stop'; "
                  "$s=Get-AuthenticodeSignature -LiteralPath $env:LEXLOOM_CHECK_FILE; "
                  "if ($s.Status -ne 'Valid') {exit 1}; $s.SignerCertificate.Thumbprint")
        result = subprocess.run(
            [str(shell), '-NoProfile', '-NonInteractive', '-Command', script],
            env=dict(os.environ, LEXLOOM_CHECK_FILE=str(path)), timeout=20,
            creationflags=subprocess.CREATE_NO_WINDOW, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        _verify(digest, '' if result.returncode else result.stdout.decode('ascii').strip())
        # Dependencies of this exact build are all Windows system libraries.
        return c.CDLL(str(path), winmode=0x800)
    finally:
        _bind(kernel, 'CloseHandle', Bool, Ptr)(handle)


def _library(directory: Path):
    for name in BUILDS:
        try:
            return _load(directory / name)
        except OSError:
            continue
    raise PermissionError('Missing signed Steamworks SDK')


def _valid_id(s: str) -> bool:
    return bool(isinstance(s, str) and re.fullmatch('[1-9][0-9]{0,19}', s) and int(s) < INVALID)


def same_revision(proof: dict, current: dict, keys: tuple[str, ...] = REVISION) -> bool:
    """Steam may reorder tags and dependencies. Keep multiplicity and preview order."""
    for key in keys:
        before, after = proof[key], current[key]
        if key in ('tags', 'children'):
            before, after = sorted(before), sorted(after)
        if before != after:
            return False
    return True


def validate(owner: str, app: str, item: str, proof: dict | None, tags=None,
             visibility=None, dependency=None, gallery=None, delete=None) -> None:
    if app != APP or not all(map(_valid_id, (owner, item))):
        raise ValueError('Invalid Workshop target')
    count = sum(x is not None for x in (tags, visibility, dependency, gallery, delete))
    if not count and proof is None:
        return
    if count != 1 or not isinstance(proof, dict) or not all(k in proof for k in REVISION):
        raise ValueError('Expected a single confirmed change')
    if delete is not None and (delete is not True or not all(k in proof for k in GALLERY)):
        raise ValueError('Invalid Workshop deletion')
    if tags is not None and (not isinstance(tags, list) or not tags
            or not all(isinstance(s, str) and s and s == s.strip() and s.isprintable()
                       and ',' not in s for s in tags)
            or len(set(s.casefold() for s in tags)) != len(tags)
            or len(','.join(tags).encode()) > 1024):
        raise ValueError('Invalid Workshop tag replacement')
    if visibility is not None and (type(visibility) is not int or visibility not in range(4)):
        raise ValueError('Invalid Workshop visibility')
    if dependency is not None and (not _valid_id(dependency['child']) or dependency['child'] == item
                                   or type(dependency['enabled']) is not bool):
        raise ValueError('Invalid Workshop dependency')
    if gallery is not None:
        index = gallery['replace']
        if (not all(k in proof for k in GALLERY) or not re.fullmatch('[0-9a-f]{64}', gallery['sha256'])
                or (index is not None and (index not in proof['gallery_names'] or index not in proof['gallery']))):
            raise ValueError('Invalid Workshop image or replacement index')


def _stage(folder: Path, gallery: dict) -> Path:
    path = Path(gallery['path'])
    if not path.is_absolute() or path.is_symlink() or not path.is_file():
        raise ValueError('Invalid Workshop image path')
    with path.open('rb') as stream:
        data = stream.read(2097153)
    if (len(data) > 2097152 or not data.startswith(b'\xff\xd8') or not data.endswith(b'\xff\xd9')
            or hashlib.sha256(data).hexdigest() != gallery['sha256']):
        raise ValueError('Workshop image changed')
    staged = folder / ('lexloom-' + gallery['sha256'] + '.jpg')
    with staged.open('xb') as stream:
        stream.write(data)
    return staged


class SearchLimited(OSError):
    pass


class Session:
    def __init__(self, sdk):
        self.sdk = sdk
        # SteamClient() still returns v017. The flat UGC export expects v019.
        client = _bind(sdk, 'SteamInternal_CreateInterface', Ptr, Str)(b'SteamClient019')
        user = _bind(sdk, 'SteamAPI_GetHSteamUser', Int)()
        pipe = _bind(sdk, 'SteamAPI_GetHSteamPipe', Int)()
        if not (client and user and pipe):
            raise OSError('Steam client unavailable')

        def interface(name, version):
            ids = (pipe,) if name == 'Utils' else (user, pipe)
            fn = _bind(sdk, 'SteamAPI_ISteamClient_GetISteam' + name, Ptr, Ptr, *(Int for _ in ids), Str)
            ptr = fn(client, *ids, version)
            if not ptr:
                raise OSError('Steamworks interface unavailable')
            return ptr

        self.utils = interface('Utils', b'SteamUtils009')
        self.user = interface('User', b'SteamUser020')
        self.apps = interface('Apps', b'STEAMAPPS_INTERFACE_VERSION008')
        self.ugc = interface('UGC', b'STEAMUGC_INTERFACE_VERSION013')

    def account(self, owner):
        if (not _bind(self.sdk, 'SteamAPI_ISteamUser_BLoggedOn', Bool, Ptr)(self.user)
                or _bind(self.sdk, 'SteamAPI_ISteamUtils_GetAppID', U32, Ptr)(self.utils) != int(APP)
                or not _bind(self.sdk, 'SteamAPI_ISteamApps_BIsSubscribedApp', Bool,
                             Ptr, U32)(self.apps, int(APP))
                or _bind(self.sdk, 'SteamAPI_ISteamUser_GetSteamID', U64, Ptr)(self.user) != int(owner)):
            raise PermissionError('Steam account or license mismatch')

    def method(self, name, result, *args):
        return _bind(self.sdk, 'SteamAPI_ISteamUGC_' + name, result, Ptr, *args)

    def wait(self, call, response, callback):
        failed = Bool()
        completed = _bind(self.sdk, 'SteamAPI_ISteamUtils_IsAPICallCompleted', Bool, Ptr, U64, Ptr)
        result = _bind(self.sdk, 'SteamAPI_ISteamUtils_GetAPICallResult', Bool,
                       Ptr, U64, Ptr, Int, Int, Ptr)
        deadline = time.monotonic() + 14
        if not call:
            raise OSError('Steamworks call unavailable')
        while not completed(self.utils, call, c.byref(failed)):
            if time.monotonic() >= deadline:
                raise TimeoutError('Steamworks timeout')
            time.sleep(0.05)
        if (failed.value or not result(self.utils, call, c.byref(response), c.sizeof(response),
                                      callback, c.byref(failed))
                or failed.value or response.result != 1):
            raise OSError('Steamworks result not confirmed')

    def subscriptions(self) -> list[str]:
        count = self.method('GetNumSubscribedItems', U32)(self.ugc)
        if count > 100000:
            raise OSError('Invalid subscription count')
        if not count:
            return []
        ids = (U64 * count)()
        received = self.method('GetSubscribedItems', U32, Ptr, U32)(self.ugc, ids, count)
        if received != count:
            raise OSError('Subscription list changed')
        return [str(item) for item in ids if item and item != INVALID]

    def search(self, text: str) -> list[dict]:
        """SDK 1.46, first page of public CK3 items ranked by text relevance."""
        if not isinstance(text, str) or not text.strip() or len(text) > 160 or '\0' in text:
            raise ValueError('Invalid Workshop search')
        create = self.method('CreateQueryAllUGCRequest', U64, Int, Int, U32, U32, U32)
        handle = create(self.ugc, 11, 0, 0, int(APP), 1)
        if handle == INVALID:
            raise OSError('Steamworks query unavailable')
        try:
            if (not self.method('SetSearchText', Bool, U64, Str)(self.ugc, handle, text.encode())
                    or not self.method('SetReturnChildren', Bool, U64, Bool)(self.ugc, handle, True)):
                raise OSError('Incomplete search')
            query = Query()
            try:
                self.wait(self.method('SendQueryUGCRequest', U64, U64)(self.ugc, handle), query, 3401)
            except OSError:
                if query.result == 84:  # k_EResultRateLimitExceeded
                    raise SearchLimited from None
                raise
            if query.handle != handle or query.count > 50:
                raise OSError('Invalid search response')
            rows = []
            read = self.method('GetQueryUGCResult', Bool, U64, U32, Ptr)
            children = self.method('GetQueryUGCChildren', Bool, U64, U32, Ptr, U32)
            for i in range(query.count):
                row = Details()
                if not read(self.ugc, handle, i, c.byref(row)) or row.result != 1:
                    raise OSError('Incomplete search result')
                if row.kind or row.app != int(APP) or row.banned or row.visibility != 0:
                    continue
                if row.num_children > 10000:
                    raise OSError('Invalid dependency count')
                ids = (U64 * row.num_children)()
                if row.num_children and not children(self.ugc, handle, i, ids, len(ids)):
                    raise OSError('Missing dependencies')
                rows.append(dict(publishedfileid=str(row.item), title=row.title.decode(errors='replace'),
                                 consumer_appid=APP, file_type=0, time_updated=row.updated,
                                 num_children=len(ids), children=list(map(str, ids))))
            return rows
        finally:
            self.method('ReleaseQueryUGCRequest', Bool, U64)(self.ugc, handle)

    @contextmanager
    def query(self, item):
        handle = self.method('CreateQueryUGCDetailsRequest', U64, Ptr, U32)(
            self.ugc, c.byref(U64(int(item))), 1)
        if handle == INVALID:
            raise OSError('Steamworks query unavailable')
        try:
            for name in ('SetReturnChildren', 'SetReturnAdditionalPreviews'):
                if not self.method(name, Bool, U64, Bool)(self.ugc, handle, True):
                    raise OSError('Incomplete Steamworks query')
            query, row = Query(), Details()
            self.wait(self.method('SendQueryUGCRequest', U64, U64)(self.ugc, handle), query, 3401)
            if (query.handle != handle or query.count != 1 or query.cached
                    or not self.method('GetQueryUGCResult', Bool, U64, U32, Ptr)(
                        self.ugc, handle, 0, c.byref(row))
                    or row.result != 1 or row.kind != 0 or row.item != int(item)
                    or row.app != int(APP) or row.truncated
                    or row.visibility not in range(4) or row.num_children > 10000):
                raise PermissionError('Incomplete or unexpected Workshop item')
            yield handle, row
        finally:
            self.method('ReleaseQueryUGCRequest', Bool, U64)(self.ugc, handle)

    def inspect(self, owner, item):
        self.account(owner)
        with self.query(item) as (handle, row):
            if row.owner != int(owner):
                raise PermissionError('Unexpected Workshop owner')
            children = (U64 * row.num_children)()
            if row.num_children and not self.method('GetQueryUGCChildren', Bool, U64, U32, Ptr, U32)(
                    self.ugc, handle, 0, children, len(children)):
                raise OSError('Incomplete Workshop dependencies')
            statistics = {}
            for name, kind in [('views', 6), ('subscriptions', 0), ('favorited', 1)]:
                value = U64()
                ok = self.method('GetQueryUGCStatistic', Bool, U64, U32, Int, Ptr)(
                    self.ugc, handle, 0, kind, c.byref(value))
                statistics[name] = value.value if ok else None
            gallery, names, self.preview_hashes = self.previews(handle)
            self.account(owner)
            return dict(owner=owner, app=APP, item=item, title=row.title.decode(),
                        updated=row.updated, created=row.created, visibility=row.visibility,
                        children=list(map(str, children)), tags=row.tags.decode().split(',') if row.tags else [],
                        gallery=gallery, gallery_names=names, statistics=statistics,
                        gallery_revision=hashlib.sha256(b''.join(self.preview_hashes)).hexdigest())

    def previews(self, handle):
        count = self.method('GetQueryUGCNumAdditionalPreviews', U32, U64, U32)(self.ugc, handle, 0)
        if count > 1000:
            raise OSError('Invalid Workshop preview count')
        names, hashes = {}, []
        for i in range(count):
            url, name, kind = c.create_string_buffer(4096), c.create_string_buffer(512), Int()
            if not self.method('GetQueryUGCAdditionalPreview', Bool, U64, U32, U32, Ptr, U32, Ptr, U32, Ptr)(
                    self.ugc, handle, 0, i, url, len(url), name, len(name), c.byref(kind)):
                raise OSError('Incomplete Workshop previews')
            match = re.search(rb'(?:^|_)(lexloom-[0-9a-f]{64}\.jpg)$', name.value)
            if match and kind.value == 0:
                names[str(i)] = match[1].decode('ascii')
            # Bind every position, including unmanaged previews, without retaining URLs.
            hashes.append(hashlib.sha256(b'\0'.join((bytes(kind), name.value,
                                                     urlsplit(url.value).path))).digest())
        return list(map(str, range(count))), names, hashes

    def dependency(self, owner, item, child, enabled):
        if enabled:
            with self.query(child) as (_, row):
                if row.banned:
                    raise PermissionError('Workshop dependency unavailable')
        self.account(owner)
        result = Dependency()
        action, callback = ('AddDependency', 3412) if enabled else ('RemoveDependency', 3413)
        self.wait(self.method(action, U64, U64, U64)(self.ugc, int(item), int(child)), result, callback)
        if result.parent != int(item) or result.child != int(child):
            raise OSError('Workshop dependency not confirmed')

    def submit(self, owner, item, tags=None, visibility=None, image=None, index=None):
        self.account(owner)
        handle = self.method('StartItemUpdate', U64, U32, U64)(self.ugc, int(APP), int(item))
        if handle == INVALID:
            raise OSError('Steamworks preparation failed')
        if tags is not None:
            strings = (Str * len(tags))(*(tag.encode() for tag in tags))
            fields = Tags(strings, len(tags))
            ok = self.method('SetItemTags', Bool, U64, Ptr)(self.ugc, handle, c.byref(fields))
        elif visibility is not None:
            ok = self.method('SetItemVisibility', Bool, U64, Int)(self.ugc, handle, visibility)
        elif index is None:
            ok = self.method('AddItemPreviewFile', Bool, U64, Str, Int)(self.ugc, handle, image, 0)
        else:
            ok = self.method('UpdateItemPreviewFile', Bool, U64, U32, Str)(self.ugc, handle, int(index), image)
        if not ok:
            raise OSError('Steamworks update rejected')
        self.account(owner)
        result = Submission()
        self.wait(self.method('SubmitItemUpdate', U64, U64, Str)(self.ugc, handle, None), result, 3404)
        if result.item != int(item) or result.agreement:
            raise OSError('Steamworks update not confirmed')


def _gallery(session, current: dict, proof: dict, gallery: dict) -> dict:
    owner, item = current['owner'], current['item']
    index = gallery['replace']
    target = str(len(proof['gallery'])) if index is None else index
    name = 'lexloom-' + gallery['sha256'] + '.jpg'
    if current['gallery_names'].get(target) == name:
        return current
    if (name in current['gallery_names'].values()
            or not same_revision(proof, current, REVISION + GALLERY)):
        raise PermissionError('Workshop gallery changed')
    before = session.preview_hashes
    with TemporaryDirectory(prefix='lexloom-preview-') as tmp:
        path = _stage(Path(tmp), gallery)
        session.submit(owner, item, image=str(path).encode(), index=index)
    actual = session.inspect(owner, item)
    if (actual['gallery_names'].get(target) != name
            or len(session.preview_hashes) != len(before) + int(index is None)
            or any(value != session.preview_hashes[i] for i, value in enumerate(before) if str(i) != index)):
        raise OSError('Workshop gallery not confirmed')
    return actual


def execute(sdk, owner: str, app: str, item: str, proof=None, tags=None,
            visibility=None, dependency=None, gallery=None, delete=None) -> dict:
    validate(owner, app, item, proof, tags, visibility, dependency, gallery, delete)
    session = Session(sdk)
    current = session.inspect(owner, item)
    if proof is None:
        return current
    if any(proof[k] != current[k] for k in ('owner', 'app', 'item', 'title', 'created')):
        raise PermissionError('Steamworks item changed')
    if delete is True:
        if not same_revision(proof, current, REVISION + GALLERY):
            raise PermissionError('Steamworks item changed')
        result = Deletion()
        session.account(owner)
        call = session.method('DeleteItem', U64, U64)(session.ugc, int(item))
        session.wait(call, result, 3417)
        if result.item != int(item):
            raise OSError('Missing Steamworks deletion receipt')
        session.account(owner)
        return dict(current, deleted_item=item)
    if gallery is not None:
        return _gallery(session, current, proof, gallery)
    if tags is not None:
        def satisfied(data):
            return sorted(data['tags']) == sorted(tags)
    elif visibility is not None:
        def satisfied(data):
            return data['visibility'] == visibility
    else:
        child = dependency['child']
        expected = [value for value in proof['children'] if value != child]
        if dependency['enabled']:
            expected.append(child)

        def satisfied(data):
            return sorted(data['children']) == sorted(expected)

    if satisfied(current):
        return current
    if not same_revision(proof, current):
        raise PermissionError('Steamworks revision changed')
    if dependency is not None:
        session.dependency(owner, item, **dependency)
    else:
        session.submit(owner, item, tags, visibility)
    actual = session.inspect(owner, item)
    if not satisfied(actual):
        raise OSError('Steamworks update not confirmed')
    return actual


def _search_main() -> None:
    """Read-only protocol. No mutation requests or credentials on this channel."""
    try:
        config = json.loads(sys.stdin.buffer.readline())
        sdk = _library(Path(config['directory']))
        if not _bind(sdk, 'SteamAPI_Init', Bool)():
            raise OSError('Steamworks init failed')
        try:
            session = Session(sdk)
            for line in sys.stdin.buffer:
                session.account(config['owner'])
                try:
                    title = json.loads(line)
                    rows = session.subscriptions() if title is None else session.search(title)
                except SearchLimited:
                    print('\nLEXLOOM:84', flush=True)
                    continue
                print('\nLEXLOOM:' + json.dumps(rows), flush=True)
        finally:
            _bind(sdk, 'SteamAPI_Shutdown', None)()
    except Exception:
        print('\nLEXLOOM:null', flush=True)


def _main() -> None:
    try:
        request = json.load(sys.stdin)
        sdk = _library(Path(request.pop('directory')))
        if not _bind(sdk, 'SteamAPI_Init', Bool)():
            raise OSError('Steamworks init failed')
        try:
            response = dict(ok=True, data=execute(sdk, **request))
        finally:
            _bind(sdk, 'SteamAPI_Shutdown', None)()
    except PermissionError:
        response = dict(error='mismatch')
    except Exception:
        response = dict(error='unavailable')
    print('\nLEXLOOM:' + json.dumps(response))


if __name__ == '__main__':
    if sys.argv[1:] == ['--search']:
        _search_main()
    else:
        _main()
