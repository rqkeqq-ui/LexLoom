"""Explicit Workshop handoff shared by the desktop and approved MCP requests."""
from __future__ import annotations

from pathlib import Path
from collections.abc import Callable
import re
import shutil
import subprocess
import tempfile
import time

from . import publication
from .library import Library, Mod
from .projects import ProjectView


def run_steam(executable: Path, account: str, vdf: Path) -> int:
    # Authentication, including Steam Guard, stays in SteamCMD's own console.
    command = [str(executable),'+login',account,'+workshop_build_item',str(vdf),'+quit']
    return subprocess.run(command, cwd=executable.parent, check=False,
                          creationflags=getattr(subprocess,'CREATE_NEW_CONSOLE',0)).returncode


def _value(value: str) -> str:
    if '\x00' in value:
        raise ValueError('Недопустимый символ в описании')
    return value.replace('\\','\\\\').replace('"','\\"').replace('\r','')


def verify_owner(session, account: str, owner: str, app: str, item: str) -> int:
    """A signed-in name alone does not establish ownership of an update target."""
    def current() -> bool:
        return bool(session.authenticated is True and session.account == account
                    and isinstance(owner, str) and re.fullmatch('[1-9][0-9]{0,19}', owner)
                    and session.steam_id == owner)

    if not current():
        raise PermissionError('Войдите в Steam перед отправкой')
    if item:
        if not re.fullmatch('[1-9][0-9]{0,19}', item):
            raise ValueError('Проверьте ID Workshop')
        proof = session.owned_status([item]).get(item)
        if (not current() or not proof or proof.get('owner') != owner
                or proof.get('app') != app or proof.get('status') != 'published'):
            raise PermissionError('Steam не подтвердил владельца публикации')
        return int(proof.get('updated') or 0)
    return 0


def upload(library: Library, mod: Mod, view: ProjectView, pages: dict, language: str,
           item: str, cover: bytes | publication.CoverFiles | None, *, executable: str, account: str, visibility: int,
           confirmed: bool, transport: Callable[[Path,str,Path],str] | None = None,
           require_original: bool = True, versions=None, ugc=None, request_id: str = '',
           submit_owner: str = '') -> dict:
    if not confirmed or library.profile.id!='ck3' or mod.game!='ck3':
        raise ValueError('Подтвердите отправку для выбранного мода CK3')
    exe = Path(executable)
    if not exe.is_absolute() or exe.name.lower()!='steamcmd.exe' or not exe.is_file():
        raise ValueError('Выберите установленный steamcmd.exe')
    if not re.fullmatch('[a-zA-Z0-9_]{2,64}',account) or account.lower()=='anonymous':
        raise ValueError('Проверьте имя учётной записи Steam')
    if visibility not in (0,1,2,3):
        raise ValueError('Проверьте доступность публикации')
    from . import workshop_requests
    workshop_requests.check_available(library, mod.mod_id, request_id)
    draft = publication.load(library,mod)
    if not item and draft['id']:
        raise ValueError('Уже есть ID публикации. Проверьте его перед обновлением.')
    package = publication.prepare(library,mod,view,pages,language,item,cover,include_cover=bool(cover),
                                  require_original=require_original,versions=versions)
    current = pages[language]
    # ConPTY's command reader loses non-ASCII path characters even when
    # SteamCMD is able to read UTF-8 titles and descriptions inside the VDF.
    from .steam_receipts import staging_prefix
    stage = next((base for base in (Path(tempfile.gettempdir()), exe.parent)
                  if str(base).isascii() and len(str(base)) < 110 and not re.search(r'[;"\r\n]', str(base))), None)
    if stage is None:
        raise ValueError('SteamCMD requires a short ASCII temporary path')
    with tempfile.TemporaryDirectory(dir=stage, prefix=staging_prefix(package.parent)) as tmp:
        root = Path(tmp)
        content = root/'content'
        target = library.target
        loc = Path(library.profile.roots[0])/'replace'/target/f'zz_lexloom_{mod.mod_id}_l_{target}.yml'
        files = [library.profile.metadata,loc]
        if cover:
            files.append(Path('thumbnail.png'))
        for relative in files:
            src = package/relative
            if src.resolve()!=src.absolute() or not src.is_file():
                raise ValueError('Проверьте файлы подготовленного пакета')
            dest = content/relative
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(src,dest)
        fields = dict(appid=library.profile.app_id,publishedfileid=item or '0',
                      contentfolder=content.as_posix(),visibility=str(visibility),
                      title=current['title'],description=publication.credited(current['text'],language))
        if cover:
            preview = content/'thumbnail.png'
            if isinstance(cover,publication.CoverFiles):
                preview = content/'thumbnail.jpg'
                preview.write_bytes(cover.thumbnail)
            fields['previewfile'] = preview.as_posix()
        config = root/'workshop.vdf'
        lines = [f'    "{k}" "{_value(v)}"' for k,v in fields.items()]
        config.write_text('"workshopitem"\n{\n'+'\n'.join(lines)+'\n}\n',encoding='utf-8')
        from .steam_session import AssignedItem
        if request_id:
            workshop_requests.begin_submission(library, request_id, mod.mod_id)
        allocated = False
        try:
            receipt = transport(exe,account,config) if transport else ''
        except AssignedItem as pending:
            if item or pending.item == mod.mod_id:
                raise
            # Keep the new binding even if private or the public API is unavailable.
            # The input ID of an existing item cannot prove an update.
            from ck3loc.core.workshop_api import fetch_details
            receipt = pending.item
            if request_id:
                workshop_requests.assigned(library, request_id, receipt, pending.owner)
                allocated = True
            from .steam_session import owner_details
            info = owner_details(pending.owner, receipt, fetch_details([receipt], timeout=6).get(receipt)) if pending.owner else None
            if not (info and info.result_ok and info.item_id == receipt and info.creator == pending.owner
                    and info.app_id == str(library.profile.app_id) and info.title == current['title']):
                publication.save(library,mod,pages,language,receipt,package=package,
                                 include_cover=bool(cover), require_original=require_original,versions=versions)
                raise
        code = 0 if transport else run_steam(exe,account,config)
        match = re.search(r'(?im)^\s*"publishedfileid"\s+"([1-9][0-9]{0,19})"\s*$',
                          config.read_text(encoding='utf-8-sig'))
        recorded = match[1] if match else ''
        if not recorded and transport and receipt and not item:
            from .steam_receipts import receipts
            recorded = receipts(exe.parent,str(library.profile.app_id)).get(root,('',0))[0]
        if not recorded or (item and item!=recorded) or (transport and receipt!=recorded):
            raise ValueError('SteamCMD не подтвердил ID. Проверьте свои публикации перед повтором.')
        verified = not code and (not item or transport is not None)
        if verified and request_id and submit_owner and not item and not allocated:
            # Preserve the ID independently before trying either editable draft or local receipt.
            workshop_requests.assigned(library, request_id, recorded, submit_owner)
        stamp = int(time.time()) if verified else 0
        try:
            if verified:
                publication.confirm(library,mod,package,recorded,stamp,visibility,
                                    stamp if not item else draft.get('created',0))
            result = publication.save(library,mod,pages,language,recorded,package=package,
                                      include_cover=bool(cover), require_original=require_original,
                                      published=stamp,visibility=visibility if verified else None,
                                      new_item=not item and verified,versions=versions)
        except (OSError,ValueError,TypeError):
            if not verified:
                raise
            return dict(id=recorded,package=str(package),updated=stamp,visibility=visibility,
                        recovered=True,saveFailed=True)
        if code:
            raise ValueError(f'SteamCMD завершился с кодом {code}. Проверьте Workshop и ID {match[1]}.')
        if item and not transport:
            # The input VDF already contained this ID. A zero exit status alone is not a receipt.
            raise ValueError(f'Обновление не подтверждено. Проверьте дату и содержимое в Workshop, ID {item}, перед повторной отправкой.')
        if verified and ugc is not None and ugc.account==account:
            try:
                result['metadata'] = sync_metadata(ugc,result)
            except (OSError,ValueError):
                result['metadata'] = {}
        return result


def metadata_plan(original: str, enabled: bool, versions: list[str]) -> dict:
    from ck3loc.core.community_db import configured_workshop_id
    database = configured_workshop_id()
    valid = original.isascii() and original.isdigit() and 0<int(original)<2**64
    return dict(category='Translation',database=database,original=original if valid else '',
                requireOriginal=enabled,versions=list(versions))


def sync_metadata(session, draft: dict) -> dict:
    """Reconcile a confirmed item via an owner-authenticated UGC session. Never create an item."""
    import hashlib
    item = draft['id']
    if draft['game']!='ck3' or not item.isdecimal():
        raise ValueError('Проверьте игру и ID публикации')
    plan = metadata_plan(draft['original'],draft['requireOriginal'],draft['versions'])
    database,original = plan['database'],plan['original']
    if not database or database in (original,item) or original==item:
        raise ValueError('Проверьте зависимости')
    def inspect():
        info = session.inspect(item)
        if (not session.steam_id or info.get('owner')!=session.steam_id or info.get('app')!='1158310'
                or not all(isinstance(info.get(k),list) for k in ('children','tags','gallery'))):
            raise ValueError('Владелец и данные публикации не подтверждены')
        return info
    info = inspect()
    known = publication.VERSION_OPTIONS['1158310']
    wanted = publication.version_tags([*info['tags'],'Translation'],known,plan['versions'])
    path = Path(draft['package'])/'workshop/gallery.jpg'
    digest = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else ''
    def attempt(fn,*args):
        try:
            fn(item,*args)
        except (OSError,ValueError):
            pass  # Only readback can settle a lost response.
    if set(wanted)!=set(info['tags']):
        attempt(session.set_tags,wanted)
    for child,enabled in ((original,plan['requireOriginal']),(database,True)):
        if child and (child in info['children'])!=enabled:
            attempt(session.dependency,child,enabled)
    if digest and digest not in info['gallery']:
        attempt(session.put_gallery,path,digest)
    final = inspect()
    return dict(original=bool(original) and (original in final['children'])==plan['requireOriginal'],
                database=database in final['children'],translation='Translation' in final['tags'],
                versions=set(wanted)==set(final['tags']),gallery=bool(digest and digest in final['gallery']))
