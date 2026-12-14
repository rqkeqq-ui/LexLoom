"""Local publication drafts and versioned, allow-listed patch directories. No Steam writes."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import tempfile
import uuid

from ck3loc.core import settings
from ck3loc.core.descriptor import Descriptor
from ck3loc.core.locparser import build_new_file, LocFile
from ck3loc.core.updates import REPOSITORY
from .library import Library, Mod, inside
from .projects import ProjectView, project_view

CREDIT = 'Перевод подготовлен с помощью'
TITLE = '{mod} [{lang}]'
LEGACY_TITLE = '{mod} — {lang}'


@dataclass(frozen=True)
class CoverFiles:
    png: bytes
    thumbnail: bytes
    gallery: bytes


def title_for(name: str, target: str, template: str = TITLE) -> str:
    if not template or template == LEGACY_TITLE:
        template = TITLE
    code = CODES.get(target)
    if not code:
        if not re.fullmatch('[a-zA-Z]{2,3}', target):
            raise ValueError('Неизвестный код языка перевода')
        code = target
    code = code.upper()
    if template == TITLE and name.rstrip().upper().endswith(f'[{code}]'):
        return name
    return template.replace('{lang}', code).replace('{mod}', name)



LANGUAGES = {'ru':'Русский','en':'English','fr':'Français','de':'Deutsch','es':'Español',
             'ko':'한국어','zh':'简体中文','pt':'Português','pl':'Polski','it':'Italiano','ja':'日本語'}
CODES = {'russian':'ru','english':'en','french':'fr','german':'de','spanish':'es',
         'korean':'ko','simp_chinese':'zh','braz_por':'pt','polish':'pl','italian':'it','japanese':'ja',
         'portuguese':'pt','turkish':'tr','ukrainian':'uk','dutch':'nl','traditional_chinese':'zh',
         'latam':'es','brazilian':'pt','schinese':'zh','chinese':'zh','swedish':'sv','czech':'cs'}


DATABASE = 'https://steamcommunity.com/sharedfiles/filedetails/?id=3799038632'
SIGNATURES = {
    'ru':(CREDIT+' LexLoom','Глоссарий переводчика (необязателен для игры)'),
    'en':('Translated with LexLoom','Translation glossary (optional for players)'),
    'de':('Übersetzt mit LexLoom','Glossar (für Spieler optional)'),
    'fr':('Traduit avec LexLoom','Glossaire de traduction (facultatif en jeu)'),
    'es':('Traducido con LexLoom','Glosario de traducción (opcional para jugar)'),
    'pt':('Traduzido com LexLoom','Glossário de tradução (opcional para jogar)'),
    'it':('Tradotto con LexLoom','Glossario (facoltativo per giocare)'),
    'ko':('LexLoom으로 번역','번역 용어집 (게임에는 선택 사항)'),
    'zh':('使用 LexLoom 翻译','翻译术语表（游戏无需安装）'),
    'pl':('Przetłumaczono za pomocą LexLoom','Glosariusz (opcjonalny w grze)'),
    'ja':('LexLoom で翻訳','翻訳用語集（ゲームには不要）'),
}


def signature(language: str) -> tuple[str, str, str]:
    label, glossary = SIGNATURES[language]
    glossary = glossary.split(' (')[0].split('（')[0]
    return label, glossary, 'Community Database'


def _footer(language: str, *, legacy: bool = False, include_database: bool = True) -> str:
    label, glossary, database = signature(language)
    credit = label.replace('LexLoom', f'[url={REPOSITORY}][b]LexLoom[/b][/url]')
    if not include_database:
        return f'[hr][/hr]\n{credit}'
    link = f'[url={DATABASE}][b]{database}[/b][/url]'
    if legacy:
        previous = ('Глоссарий переводчика (необязательно для игры). Помогает согласовать перевод терминов.'
                    if language=='ru' else SIGNATURES[language][1])
        return f'[hr][/hr]\n{credit}\n{link}\n{previous}'
    return f'[hr][/hr]\n{credit}\n{glossary} — {link}'


def credited(text: str, language: str = 'ru', *, include_database: bool = True) -> str:
    body = text.rstrip()
    for lang, (label, glossary) in SIGNATURES.items():
        old = f'[url={REPOSITORY}]{label}[/url]\n[url={DATABASE}]{glossary}[/url]'
        for suffix in (_footer(lang), _footer(lang,legacy=True), _footer(lang,include_database=False), old):
            if body == suffix or body.endswith('\n'+suffix):
                body = body[:-len(suffix)].rstrip()
    for legacy in (REPOSITORY, SIGNATURES['ru'][0]):
        if body == legacy or body.endswith('\n'+legacy):
            body = body[:-len(legacy)].rstrip()
    return (body+'\n\n' if body else '')+_footer(language,include_database=include_database)


def owned(view: ProjectView) -> list[tuple[str,str]]:
    return [(line.key,line.target) for line in view.lines if line.category=='translated'
            and line.origin in ('manual','llm','service') and line.target and not line.errors]


def _directory(library: Library, mod: Mod) -> Path:
    if library.profile.id!=mod.game:
        raise ValueError('Изменилась игра')
    scope = [mod.game,mod.mod_id,library.source,library.target]
    root = library.cache/'publications'/mod.game/hashlib.sha256(json.dumps(scope).encode()).hexdigest()[:32]
    if not inside(root,library.cache) or any(inside(root,p) for p,_ in library.roots):
        raise ValueError('Папка пакета недоступна')
    return root


def _validate(mod: Mod, pages: dict, language: str, item: str) -> None:
    if item and (not re.fullmatch('[1-9][0-9]{0,19}',item) or item==mod.mod_id or int(item)>=2**64):
        raise ValueError('Укажите ID своей публикации, отличный от ID оригинала')
    if language not in pages or pages.keys()-LANGUAGES.keys():
        raise ValueError('Проверьте языки страницы')
    for page in pages.values():
        if not isinstance(page.get('text'),str) or not isinstance(page.get('title'),str):
            raise ValueError('Проверьте описание')
        if not isinstance(page.get('cursor'),int) or page['cursor']<0:
            raise ValueError('Проверьте позицию курсора')


def load(library: Library, mod: Mod) -> dict:
    root = _directory(library,mod)
    path = root/'draft.json'
    if path.exists():
        if not inside(path,root):
            raise ValueError('Черновик за пределами проекта')
        draft = json.loads(path.read_text(encoding='utf-8'))
        _validate(mod,draft['pages'],draft['language'],draft['id'])
        draft.setdefault('includeCover', True)
        draft.setdefault('package', '')
        if not draft['id'] and mod.game=='ck3':
            from .workshop_requests import allocated_item
            item = allocated_item(library, mod.mod_id)
            if item and item not in draft.get('detached', []):
                _validate(mod,draft['pages'],draft['language'],item)
                draft.update(id=item)
        if not draft['id'] and mod.game=='ck3':
            from .steam_receipts import recover
            item,stamp = recover(root,str(library.profile.app_id))
            if item and item!=mod.mod_id:
                draft.update(id=item,updated=stamp,recovered=True)
        if draft.get('package'):
            package = Path(draft['package'])
            if (not re.fullmatch('patch-[0-9a-f]{16}',package.name)
                    or package.parent != root or not inside(package,root) or not package.is_dir()):
                draft['package'] = ''
        receipt = root/'confirmed.json'
        if receipt.is_file() and inside(receipt,root):
            proof = json.loads(receipt.read_text(encoding='utf-8'))
            if (proof.get('scope') == [mod.game,mod.mod_id,library.source,library.target]
                    and proof.get('package') == draft.get('package') and proof.get('id')
                    and draft['id'] in ('',proof['id'])):
                _validate(mod,draft['pages'],draft['language'],proof['id'])
                draft.update(id=proof['id'],updated=proof['updated'],visibility=proof['visibility'],
                             created=proof['created'],recovered=True)
        if draft['id'] and (root/f"deleted-{draft['id']}.json").is_file():
            draft['detached'] = list(dict.fromkeys([*draft.get('detached',[]),draft['id']]))
        if draft['id'] and draft['id'] in draft.get('detached',[]):
            draft.update(id='',updated=0,created=0,visibility=None,recovered=False,package='')
        return draft
    cfg = settings.load()
    title = title_for(mod.name,library.target,cfg.get('publication_title',TITLE))
    pages = {k:dict(title=title,text=cfg.get('publication_description',''),cursor=0) for k in ('ru','en')}
    return dict(pages=pages,language='ru',id='',package='',includeCover=True)


def _atomic_json(path: Path, payload: dict) -> None:
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False,mode='w',encoding='utf-8') as file:
        json.dump(payload,file,ensure_ascii=False,indent=2)
    Path(file.name).replace(path)


def detach(library: Library, mod: Mod, item: str) -> None:
    """Forget one explicitly confirmed binding, preserving draft, receipts and history."""
    draft = load(library,mod)
    if not item or draft['id']!=item:
        raise ValueError('Изменилась публикация')
    draft.update(id='',updated=0,created=0,visibility=None,recovered=False,package='',
                 detached=[*draft.get('detached',[]),item])
    _atomic_json(_directory(library,mod)/'draft.json',draft)


def attach(library: Library, mod: Mod, item: str, draft: dict) -> None:
    """Bind the reviewed draft to an owner-verified item without rewriting its pages."""
    root = _directory(library, mod)
    _validate(mod, draft['pages'], draft['language'], item)
    if (not item or draft['id'] or load(library, mod) != draft
            or (root / f'deleted-{item}.json').exists()):
        raise ValueError('Изменилась публикация')
    defaults = dict(versions=[], visibility=None, requireOriginal=True, created=0, updated=0)
    current = dict(defaults | draft, id=item, original=mod.mod_id, game=mod.game,
                   source=library.source, target=library.target,
                   detached=[key for key in draft.get('detached', []) if key != item])
    root.mkdir(parents=True, exist_ok=True)
    _atomic_json(root / 'draft.json', current)


def confirm(library: Library, mod: Mod, package: Path, item: str, stamp: int,
            visibility: int, created: int) -> None:
    proof = dict(id=item,updated=stamp,visibility=visibility,created=created,package=str(package),
                 scope=[mod.game,mod.mod_id,library.source,library.target])
    _atomic_json(_directory(library,mod)/'confirmed.json',proof)


# Last verified public readytouse_tags snapshot. Never preselect compatibility.
VERSION_OPTIONS = {'1158310': ["1.21 'Florin'", "1.20 'Crozier'", "1.19 'Scribe'",
                                "1.18 'Crane'", "1.17 'Ascendant'", "1.16 'Chamfron'", 'Older']}


def version_tags(current, known, selected):
    if any(not isinstance(s,str) or not 0<len(s)<100 or not s.isprintable() for s in selected):
        raise ValueError('Проверьте выбранные версии')
    return list(dict.fromkeys([s for s in current if s not in known] + list(selected)))


def save(library: Library, mod: Mod, pages: dict, language: str, item: str, *,
         package: Path | None = None, include_cover: bool = True, require_original: bool = True,
         published: int = 0, visibility: int | None = None, new_item: bool = False, versions=None) -> dict:
    _validate(mod,pages,language,item)
    root = _directory(library,mod)
    previous = load(library,mod)
    if item and item in previous.get('detached',[]):
        raise ValueError('Связь с публикацией удалена')
    if previous['id'] and not item:
        raise ValueError('У этой публикации уже есть ID. Сверьте его перед изменением.')
    old = previous if previous['id']==item else {}
    draft = dict(detached=previous.get('detached',[]),pages=pages,language=language,id=item,original=mod.mod_id,game=mod.game,
                 versions=version_tags([],[],old.get('versions',[]) if versions is None else versions),
                 requireOriginal=require_original,created=published if new_item else old.get('created',0),
                 updated=published or old.get('updated',0),
                 visibility=visibility if visibility is not None else old.get('visibility'),
                 source=library.source,target=library.target,includeCover=include_cover,
                 package=str(package) if package else previous['package'])
    root.mkdir(parents=True,exist_ok=True)
    _atomic_json(root/'draft.json',draft)
    if previous.get('recovered') and previous.get('id')==item:
        (root/'confirmed.json').unlink(missing_ok=True)
    return draft


def _quote(text: str) -> str:
    return json.dumps(' '.join(text.splitlines()),ensure_ascii=False)


def prepare(library: Library, mod: Mod, view: ProjectView, pages: dict, language: str,
            item: str, cover: bytes | CoverFiles | None, *, include_cover: bool = True, require_original: bool = True, versions=None) -> Path:
    _validate(mod,pages,language,item)
    if library.refresh_metadata(mod)!=mod or not view.snapshot.complete:
        raise ValueError('Описание мода изменилось. Обновите карточку.')
    fresh = project_view(mod.mod_id,library.read(mod.path))
    rows = owned(view)
    if (not fresh.snapshot.complete or fresh.snapshot.revision!=view.snapshot.revision
            or owned(fresh)!=rows):
        raise ValueError('Перевод или исходные файлы изменились. Обновите карточку.')
    if not rows:
        raise ValueError('Нет собственных актуальных переводов для пакета')
    if not all(p['title'].strip() for p in pages.values()):
        raise ValueError('Заполните названия страниц')
    if not re.fullmatch('[a-z_]+',library.target) or not re.fullmatch('[a-zA-Z0-9_-]+',mod.mod_id):
        raise ValueError('Неверные данные проекта')
    title = pages[language]['title']
    target = library.target
    data = build_new_file(target,rows)
    if [(r.key,r.value) for r in LocFile.parse_bytes(data).entries()]!=rows:
        raise ValueError('Невозможно сохранить локализацию без потери данных')
    root = _directory(library,mod)
    root.mkdir(parents=True,exist_ok=True)
    dest = root/('patch-'+uuid.uuid4().hex[:16])
    with tempfile.TemporaryDirectory(dir=root) as folder:
        package = Path(folder)/'patch'
        loc = package/library.profile.roots[0]/'replace'/target
        loc.mkdir(parents=True)
        (loc/f'zz_lexloom_{mod.mod_id}_l_{target}.yml').write_bytes(data)
        if cover and include_cover:
            (package/'thumbnail.png').write_bytes(cover.png if isinstance(cover,CoverFiles) else cover)
        meta = package/library.profile.metadata
        if meta.suffix=='.json':
            meta.parent.mkdir(parents=True,exist_ok=True)
            content = json.dumps(dict(name=title,version='1.0',dependencies=[mod.name] if require_original else []),
                                 ensure_ascii=False,indent=2)
        else:
            version = Descriptor.load(mod.path).supported_version or '1.*'
            content = f'name={_quote(title)}\nversion="1.0"\nsupported_version={_quote(version)}\n'
            if require_original:
                content += f'dependencies={{ {_quote(mod.name)} }}\n'
            content += 'tags={ "Translation" }\n'
            if item:
                content += f'remote_file_id="{item}"\n'
            if cover and include_cover:
                content += 'picture="thumbnail.png"\n'
        meta.write_text(content,encoding='utf-8')
        (package/'workshop').mkdir()
        if versions is not None:
            _atomic_json(package/'workshop'/'versions.json',version_tags([],[],versions))
        if include_cover and isinstance(cover,CoverFiles):
            (package/'workshop/thumbnail.jpg').write_bytes(cover.thumbnail)
            (package/'workshop/gallery.jpg').write_bytes(cover.gallery)
        for code,page in pages.items():
            description = credited(page['text'], code, include_database=mod.game == 'ck3')
            (package/'workshop'/f'{code}.txt').write_text(
                page['title']+'\n\n'+description,encoding='utf-8')
        package.rename(dest)
    save(library,mod,pages,language,item,package=dest,include_cover=include_cover,require_original=require_original,versions=versions)
    return dest


def _metrics(root: Path, info, checked: str) -> dict:
    """Compare public counters against this item's first public observation."""
    fields = ('views','subscriptions','favorites')
    diff = {key+'Delta':None for key in fields}
    if not info or info.visibility != 0 or not info.creator.isascii() or not info.creator.isdigit():
        return diff
    path = root / f'metrics-{info.item_id}.json'
    if not inside(path,root):
        return diff
    try:
        try:
            old = json.loads(path.read_text(encoding='utf-8'))
        except (OSError,ValueError):
            old = {}
        if not isinstance(old,dict) or old.get('creator')!=info.creator:
            old = {}
        current = dict(old,creator=info.creator)
        for key in fields:
            value = getattr(info,key)
            if value is None:
                continue
            if type(old.get(key)) is int:
                diff[key+'Delta'] = value-old[key]
            else:
                current[key] = value
                current[key+'Since'] = checked
            diff[key+'Since'] = current.get(key+'Since','')
        if current!=old:
            _atomic_json(path,current)
    except OSError:
        pass
    return diff


def _owner_proofs(owner, ids: list[str], app: str, *, details=None) -> dict:
    """Only explicit statuses from a still-current authenticated owner can retire a link."""
    account = getattr(owner,'steam_id',None)
    read = getattr(owner,'owned_status',None)
    if (not callable(read) or not isinstance(account,str) or not account.isdecimal()
            or getattr(owner,'authenticated',False) is not True):
        return {}
    try:
        from .steam_session import Session
        replies = read(ids, details=details) if isinstance(owner, Session) else read(ids)
    except (OSError,ValueError,RuntimeError):
        return {}
    if not isinstance(replies,dict) or not owner.authenticated or account!=owner.steam_id:
        return {}
    return {key:row for key,row in replies.items()
            if key in ids and isinstance(row,dict) and row.get('id')==key
            and row.get('app')==app and row.get('owner')==account
            and row.get('status') in ('published','deleted')}


def _day(stamp) -> str:
    from datetime import date
    try:
        return date.fromtimestamp(stamp).isoformat() if stamp else ''
    except (OSError, OverflowError, ValueError, TypeError):
        return ''


def owner_cards(library: Library, client) -> dict:
    """Keep only card fields. The owner fingerprint stays outside the QML model."""
    from datetime import datetime
    from . import chat_workshop_owned, workshop_requests

    # inventory() reads up to 100 pages of 100. Request the whole result once.
    result = chat_workshop_owned.owned(library, limit=10_000, client=client)
    checked = datetime.now().astimezone().isoformat(timespec='seconds')
    cards = {}
    for row in result['rows']:
        counters = row['statistics']
        links = row['links']
        absent = [link['id'] for link in links if not link['installed']]
        cards[row['item']] = dict(
            item=row['item'], title=row['title'], visibility=workshop_requests.VISIBILITY[row['visibility']],
            created=_day(row['created']), updated=_day(row['updated']), checkedAt=checked,
            ownerConfirmed=True, verified=True, verification='verified',
            views=counters.get('views'), subscriptions=counters.get('subscriptions'),
            favorites=counters.get('favorited'), uniqueVisitors=counters.get('unique_visitors'),
            lifetimeSubscriptions=counters.get('lifetime_subscriptions'),
            missingOriginal=absent[0] if len(absent)==1 else '', ambiguous=len(links)>1,
            originals={link['id']: (link['original_updated'],link['stale']) for link in links})
    return dict(cards=cards, owner=result['owner_ref'], partial=not result['complete'] or result['more'])


def mine(library: Library, mods: dict[str, Mod], *, online: bool = False, owner=None,
         inventory: dict | None = None) -> list[dict]:
    """Merge a verified inventory with local drafts without interpreting omission as deletion."""
    from datetime import datetime
    from ck3loc.core.workshop_api import fetch_details

    if inventory is not None:
        online = False

    def verified(key):
        item = details.get(key)
        if (item and item.result_ok and item.item_id==key
                and item.app_id in ('',str(library.profile.app_id))):
            return item
        return None

    drafts = []
    for mod in mods.values():
        try:
            if not (_directory(library,mod)/'draft.json').is_file():
                continue
            draft = load(library,mod)
            if draft['id']:
                drafts.append((mod,draft))
        except (OSError,ValueError,TypeError,KeyError):
            continue
    details = {}
    if online:
        ids = sorted({key for mod,draft in drafts for key in (mod.mod_id,draft['id']) if key.isdecimal()})
        for i in range(0,len(ids),80):
            details.update(fetch_details(ids[i:i+80]))
    proofs = _owner_proofs(owner,[draft['id'] for _,draft in drafts],
                            str(library.profile.app_id), details=details) if online and drafts else {}
    rows = []
    checked = datetime.now().astimezone().isoformat(timespec='seconds') if online else ''
    for mod,draft in drafts:
        info = verified(draft['id'])
        proof = proofs.get(draft['id'],{})
        if info and info.creator and info.creator!=proof.get('owner'):
            proof = {}
        if info and proof.get('status') == 'published' and mod.game == 'ck3':
            from .workshop_requests import reconcile_creation
            reconcile_creation(library, mod, info, proof['owner'])
        if proof.get('status')=='deleted':
            # Do not rewrite an editable draft or infer deletion from missing public data.
            if not info:
                path = _directory(library,mod)/f"deleted-{draft['id']}.json"
                try:
                    _atomic_json(path,dict(item=draft['id'],checkedAt=checked))
                    continue
                except OSError:
                    pass
            proof = {}
        base = verified(mod.mod_id)
        updated = getattr(info,'time_updated',0) or draft.get('updated',0)
        modified = getattr(base,'time_updated',0)
        original = _day(modified) or mod.modified
        visibility = proof.get('visibility',getattr(info,'visibility',None))
        link_original = draft.get('requireOriginal', True) and mod.mod_id.isdecimal()
        rows.append(dict(id=mod.mod_id,name=mod.name,item=draft['id'],title=draft['pages'][draft['language']]['title'],
                         originalUrl=f'https://steamcommunity.com/sharedfiles/filedetails/?id={mod.mod_id}' if link_original else '',
                         glossaryUrl=DATABASE,creator=getattr(info,'creator',''),checkedAt=checked,
                         ownerConfirmed=proof.get('status')=='published',
                         description=draft['pages'][draft['language']]['text'],
                         **_metrics(_directory(library,mod),info,checked),
                         created=_day(getattr(info,'time_created',0) or draft.get('created')),updated=_day(updated),
                         original=original,stale=bool(updated and (modified>updated if modified else original>_day(updated))),
                         visibility=draft.get('visibility') if visibility is None else visibility,
                         views=getattr(info,'views',None),subscriptions=getattr(info,'subscriptions',None),
                         favorites=getattr(info,'favorites',None),
                         verification=('verified' if info and info.result_ok else 'unknown' if online else 'local'),
                         verified=bool(info and info.result_ok)))
    if inventory is not None:
        local = {row['item']:row for row in rows}
        for item, card in inventory['cards'].items():
            row = local.get(item)
            if row is None:
                row = dict(id='', name='', glossaryUrl=DATABASE)
                rows.append(row)
            stamp, stale = card['originals'].get(row['id'], (None, None))
            row.update({k:v for k,v in card.items() if k != 'originals'})
            row.update(original=_day(stamp) or row.get('original',''), stale=stale)
    return sorted(rows,key=lambda row:row['updated'],reverse=True)
