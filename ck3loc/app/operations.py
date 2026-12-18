"""Shared CLI and stdio operations. Decisions require a separate host response."""
from __future__ import annotations

from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import time
import uuid

from ck3loc.core import adaptive, db, instructions, settings
from ck3loc.core.profiles import profile
from ck3loc.core.provenance import REMOVAL_PROVIDERS
from ck3loc.core.status import placeholder
from ck3loc.core.store import tm_lookup_variant
from ck3loc.core.tokens import validate_translation
from ck3loc.providers.registry import PROVIDERS
from .details import compare_patch, describe
from .library import Library
from .projects import Line, ProjectView, installed_view, project_view
from .queries import page
from .records import records, SECTIONS
from .chat_exchange import CATALOG as EXCHANGE_CATALOG
from . import chat_editor, chat_settings, term_exchange, translation_sessions

TEXT = {'type':'string','minLength':1,'maxLength':512}
GROUP = {'type':'string','enum':['all','remaining','translated','missing','stale','placeholder','external','errors','technical','unchanged']}
IDS = {'type':'array','items':TEXT,'minItems':1,'maxItems':500,'uniqueItems':True}
REMOVAL_PROVIDER = dict(TEXT, enum=sorted(REMOVAL_PROVIDERS))
VERSIONS = dict(IDS, minItems=0, maxItems=100, items=dict(TEXT, maxLength=99))
VISIBILITY = dict(TEXT, enum=['private', 'unlisted', 'friends', 'public'])
PAGING = {'offset':{'type':'integer','minimum':0,'maximum':10000000},
          'limit':{'type':'integer','minimum':1,'maximum':500}}
FILTER = {'query':TEXT,'group':GROUP}
PLAYSET = dict(playset_id=TEXT, playset_revision=TEXT)
PLAYSET_HELP = (' Supply playset_id and playset_revision from collection_members together to restrict '
                'to enabled installed members and count only later enabled translations.')
RETURN_ROW = dict(type='object',additionalProperties=False,required=['id','key','target'],
                  properties=dict(id=TEXT,key=TEXT,target=dict(TEXT,maxLength=32000)))
CATALOG = {
    'assignment_run': ('Run or resume the host-authorized assignment. For each waiting_agent mod read '
                       'plan_rows, return translations via agent_submit, then call again. '
                       'For waiting_steam, call assignment_run again after retry_at (Unix seconds). '
                       'Never retry uncertain external changes manually.', {}, []),
    'assignment_status': ('Page saved per-mod results and rollback IDs. Use details=true for the '
                          'journal and full candidate lists.', dict(PAGING, details={'type':'boolean'}), []),
    'assignment_stop': ('Pause the assignment between steps. In-flight changes may still finish.', {}, []),
    'assignment_resume': ('Clear a pause and resume the same delegated assignment.', {}, []),
    **EXCHANGE_CATALOG,
    **chat_editor.catalog(TEXT, PAGING),
    **chat_settings.CATALOG,
    **term_exchange.CATALOG,
    'providers_list': ('Review configured providers, presets, models and local credential availability without network calls.', {}, []),
    'service_removal_preview': ('Review unreviewed Google, DeepL or Yandex translations in one project. '
                                'Select exact keys for remove_service. Pass the same provider filter and revision.',
                                dict(PAGING, id=TEXT, provider=REMOVAL_PROVIDER), ['id']),
    'change_request': ('Prepare one action for 15 minutes. Supply a unique operation_id and reuse it on reconnect. '
                       'remove_service needs id, keys, revision and any provider filter from service_removal_preview. '
                       'It suppresses reuse in this project. remove_service_files updates only the affected '
                       'owned files. After undo, restore_service_files restores their previous bytes. '
                       'Each step requires id and the original removal action_id. '
                       'Read change_plan, then change_review to ask the user. Apply/undo/repair accept exact keys. '
                       'term_save uses source_term, target_term, mode and optional mod id. For edits and term_delete '
                       'use term_id and revision. term_accept/reject use candidate_id and revision. '
                       'term_import needs plan_id from term_import_preview. Adds only new terms. '
                       'provider_select changes the default provider. Use provider and optional model, '
                       'and preset from providers_list for OpenAI or ChatGPT. '
                       'provider_check and provider_models use provider and optional preset. '
                       'Review the destination before allowing a network check or fetching models. '
                       'instructions_set needs id, revision, guidance_mode and guidance only for custom. '
                       'memory_exclude and memory_include need id, key, memory_id and variant revision. '
                       'row_edit and row_review need id, key, row_revision and respectively target or review. '
                       'draft_edit needs id, job_id, key, target and row_revision from job_rows. '
                       'discard requires id and job_id and removes only unapplied results. '
                       'settings_set/reset need setting and revision from settings_get. Set with choice, number or enabled. '
                       'settings_pair changes defaults for future sessions with source_lang, target_lang and revision. '
                       'Restore one missing file with restore, id and output_id from outputs_verify. '
                       'remove_output takes the same fields, backs up and removes only one unchanged file. '
                       'write_options sets write_mode and build_mode for an existing CK3, HOI4, Stellaris, Victoria 3, Imperator, EU5 or EU4 project id. '
                       'EU4 output requires a stock slot (english, french, german or spanish). '
                       'index_rebuild takes no fields. local_remove moves a local mod id into recovery. '
                       'local_restore restores a recovered id after a separate review. '
                       'Review file changes including previous destinations with a separate write decision. '
                       'library_hide and library_show take id. They only change library visibility in this game. '
                       'patch_link needs original id and installed patch. patch_disable and patch_auto need id. '
                       'subscribe/unsubscribe need one Workshop item. Check workshop_installation afterwards. '
                       'subscribe_batch and unsubscribe_batch take ids. Resume with the same ordered ids '
                       'and previous_request_id after checking subscription_progress. '
                       'workshop_attach and workshop_detach link or unlink a local mod id and Workshop item. '
                       'workshop_delete permanently deletes one owned item. Supply its item ID and review separately. '
                       'Local publication_edit needs id, revision=draft_revision from publication_preview, language, '
                       'title and description. publication_package needs id and revision, with optional include_cover, '
                       'require_original, versions. Neither uploads a publication. '
                       'workshop_gallery needs item and original id for a prepared 1600x900 JPEG. '
                       'workshop_visibility needs item and visibility. workshop_metadata needs item, original mod id, '
                       'require_original, and versions from workshop_versions. Verify with workshop_item. '
                       'workshop_reconcile takes an unconfirmed creation request_id and checks its assigned ID '
                       'without retransmission. '
                       'workshop_rights needs request_id from workshop_request. After confirmation use '
                       'workshop_send with the same request_id plus the rights decision ID in action_id. '
                       'Draft needs receipt. Apply needs id '
                       'and job_id, repair needs id (only unreviewed unambiguous variable case errors), undo needs id and action_id, write needs id. CK3 service translate '
                       'needs plan_id, resume needs id and job_id. CK3 playset_apply needs playset_id, '
                       'id and patch, playset_undo needs backup_id. Both change the selected Launcher '
                       'playset only after separate confirmation. Close CK3 and Launcher first.',
                       dict(action=dict(TEXT,enum=['draft','apply','undo','write','restore','translate','resume',
                                                  'playset_apply','playset_undo','repair','workshop_rights','workshop_send','workshop_reconcile',
                                                  'workshop_delete','provider_select','provider_check','provider_models','term_import',
                                                  'workshop_metadata','workshop_visibility','workshop_gallery',
                                                  'workshop_check','steamcmd_check','workshop_forget','steamcmd_forget',
                                                  'workshop_reconnect','steamcmd_reconnect',
                                                  'publication_edit','publication_package','write_options','remove_output',
                                                  'library_hide','library_show','local_remove','local_restore','index_rebuild',
                                                  'workshop_attach','workshop_detach','subscribe_batch','unsubscribe_batch',
                                                  'subscribe','unsubscribe','patch_link','patch_disable','patch_auto',
                                                  'term_save','term_delete','term_accept','term_reject','remove_service',
                                                  'remove_service_files','restore_service_files',
                                                  'instructions_set','memory_exclude','memory_include',
                                                  'draft_edit','discard','row_edit','row_review','settings_set','settings_reset','settings_pair']),
                            source_lang=chat_settings.LANG,target_lang=chat_settings.LANG,item=TEXT,
                            versions=VERSIONS,visibility=VISIBILITY,require_original=dict(type='boolean'),
                            include_cover=dict(type='boolean'),
                            write_mode=dict(TEXT, enum=['in_mod','patch_mod']),
                            build_mode=dict(TEXT, enum=['auto','full','delta']),
                            language=TEXT,title=dict(TEXT,maxLength=180),description=dict(TEXT,maxLength=8000),
                            ids=IDS,previous_request_id=TEXT,
                            number=dict(type='integer',minimum=0,maximum=600),
                            setting=dict(TEXT,enum=chat_settings.SETTING_NAMES),choice=TEXT,enabled=dict(type='boolean'),
                            request_id=TEXT,key=TEXT,row_revision=TEXT,target=dict(TEXT,maxLength=32000),
                            review=dict(TEXT,enum=['reviewed','approved']),preset=TEXT,model=TEXT,
                            provider=dict(TEXT,enum=sorted(set(PROVIDERS) | set(REMOVAL_PROVIDERS))),
                            operation_id=TEXT,output_id=TEXT,keys=IDS,source_term=TEXT,target_term=TEXT,revision=TEXT,
                            mode=dict(TEXT,enum=['preferred','required','forbidden']),
                            guidance_mode=dict(TEXT,enum=['inherit','off','custom']),
                            guidance=dict(TEXT,maxLength=32000),
                            memory_id=dict(type='integer',minimum=1,maximum=9007199254740991),
                            term_id=dict(type='integer',minimum=1,maximum=9007199254740991),
                            candidate_id=dict(type='integer',minimum=1,maximum=9007199254740991),
                            receipt=TEXT,plan_id=TEXT,playset_id=TEXT,patch=TEXT,backup_id=TEXT,
                            id=TEXT,job_id=TEXT,action_id=TEXT),['action']),
    'outputs_verify': ('Check owned files for the current game and availability of exact archived bytes.',dict(id=TEXT),['id']),
    'change_log': ('List local decisions by client in this game, language pair and library. '
                   'Use change_status for a specific result.',dict(PAGING,client=TEXT),[]),
    'change_plan': ('Revalidate and inspect the exact proposed changes before asking for approval.',
                    dict(request_id=TEXT),['request_id']),
    'change_review': ('Request a separate interactive user decision via MCP form elicitation. Never supply approval.',
                      dict(request_id=TEXT),['request_id']),
    'change_stop': ('Cancel a pending decision or stop a running translation between batches. Completed drafts remain available.',
                    dict(request_id=TEXT),['request_id']),
    'change_status': ('Check the state and outcome of a local decision after reconnect.',
                      dict(request_id=TEXT),['request_id']),
    'collection_patch_plan': ('Check a CK3 Workshop patch against the selected playset and original. '
                              'Read only. Inspect blockers and proposed order before playset_apply.',
                              dict(playset_id=TEXT,id=TEXT,patch=TEXT),['playset_id','id','patch']),
    'collection_discover': ('List local launcher playsets by name. Empty results never select the library.',
                            dict(PAGING,query=TEXT),[]),
    'collection_members': ('Select one launcher playset by id OR exact name. Check installed, enabled and '
                           'position separately. Pass chosen installed Workshop IDs to workshop_search.',
                           dict(PAGING,id=TEXT,name=TEXT),[]),
    'workshop_jobs': ('List CK3 Workshop requests newest first. active_only includes pending, sending '
                      'and unconfirmed. Never repeat an unconfirmed submission.',
                      dict(PAGING, active_only=dict(type='boolean')), []),
    'workshop_session': ('Read local Community and SteamCMD readiness separately. No network or login. '
                         'Use change_request workshop_check or steamcmd_check to verify an existing session, '
                         'workshop_reconnect or steamcmd_reconnect with enabled for startup, '
                         'workshop_forget or steamcmd_forget for local sign-out.', {}, []),
    'workshop_installation': ('Read Steam subscription and check installed target localization separately. '
                              'Optionally wait up to 30 seconds. Repeat this read instead of subscribing twice.',
                              dict(item=TEXT,wait_seconds=dict(type='integer',minimum=0,maximum=30)),['item']),
    'workshop_search': ('Send public mod titles to Steam for a fresh translation search. Supply original '
                        'Workshop IDs. Queries up to 5 originals per page by default. Review conflicts and '
                        'unknown coverage. No subscription. An unavailable or partial search is inconclusive.',
                        dict(PAGING,ids=IDS,limit=dict(PAGING['limit'],maximum=10),playset_id=TEXT,
                             verify_ownership=dict(type='boolean')),['ids']),
    'ck3_game_coverage': ('Read-only static check of the last CK3 launch. Compare loaded localization '
                          'files with cultural name references and missing keys in the previous log. '
                          'Check unavailable and unreadable counts. Not proof of in-game rendering.', {}, []),
    'collection_report': ('Local coverage, errors, sources and installed links. Pass optional ids or plan_id '
                          'to compare current coverage with that preview. Net change includes intervening edits.' + PLAYSET_HELP,
                          dict(PAGING,ids=IDS,plan_id=TEXT,**PLAYSET),[]),
    'agent_submit': ('Return ordered translations of plan_rows for an external_llm plan in the selected game. '
                     'Use original id and key, preserve all game tokens. Send all pages before draft review. '
                     'For a fully local plan submit [] at offset 0. Only stores proposals in the local inbox for 24 hours. Never applies or writes.',
                     dict(plan_id=TEXT,offset=PAGING['offset'],rows=dict(type='array',items=RETURN_ROW,
                          minItems=0,maxItems=100)),['plan_id','offset','rows']),
    'agent_inbox': ('Pending local proposals awaiting review in LexLoom', PAGING,[]),
    'agent_review': ('Revalidate and inspect pending proposals, including incomplete returns.',
                     dict(PAGING,receipt=TEXT),['receipt']),
    'records_list': ('Read a page of history, glossary, memory or storage counts',
                     dict(PAGING,section={'type':'string','enum':list(SECTIONS)},query=TEXT,parent=TEXT),['section']),
    'local_recovery': ('List recoverable local mods for this game.', PAGING, []),
    'library_refresh': ('Rescan installed mods or a single id and refresh the index.', dict(id=TEXT), []),
    'index_status': ('Inspect the current game index before requesting index_rebuild.', {}, []),
    'library_list': ('List installed mods. Search by literal name or ID. Use details for coverage and tile counts. '
                     'Hidden entries are excluded by default. Sorting precedes paging.' + PLAYSET_HELP,
                     dict(PAGING,**PLAYSET,query=TEXT,visibility=dict(TEXT,enum=['shown','hidden','all']),
                          details=dict(type='boolean'),descending=dict(type='boolean'),
                          category=dict(TEXT,enum=['all','none','partial','full','external','errors']),
                          sort=dict(TEXT,enum=['name','id','total','done','left','changed','updated'])),[]),
    'mod_rows': ('Inspect definitions and active translations. Filter by exact file, origin, provider and review. '
                 'Total counts matching rows, summary always describes the project.',
                 dict(PAGING,id=TEXT,file=TEXT,origin=TEXT,provider=TEXT,review=TEXT,**FILTER),['id']),
    'diagnostics': ('List file issues and translation errors with reasons. Use change_request repair with id for an independent review.',dict(PAGING,id=TEXT),['id']),
    'project_info': ('Inspect project metadata, history and diagnostics',{'id':TEXT},['id']),
    'patch_candidates': ('Inspect installed translations and registered links. Optionally include cached matches, '
                         'check load order or use a connected Steam account for ownership verification.',
                         dict(PAGING,id=TEXT,playset_id=TEXT,verify_ownership=dict(type='boolean'),
                              include_cached=dict(type='boolean')),['id']),
    'patch_compare': ('Compare an original and an installed patch, 50 keys per page',
                      dict(id=TEXT,patch=TEXT,query=TEXT,page=PAGING['offset'],
                           group={'type':'string','enum':['all','extra','common','missing']}),['id','patch']),
    'publication_preview': ('Review current pages, draft revision, package files and eligible localization keys.',
                            dict(PAGING,id=TEXT),['id']),
    'publication_file': ('Read a listed file in the current local package. Base64, byte offset and limit.',
                         dict(id=TEXT, file=TEXT, package_id=TEXT, offset=dict(PAGING['offset'], maximum=2147483647),
                              limit=dict(type='integer',minimum=1,maximum=262144)), ['id','file','package_id']),
    'workshop_item': ('Fetch an owned Workshop item with statistics, requirements, visibility and tags.',
                      dict(item=TEXT), ['item']),
    'workshop_versions': ('Read the current compatible version tags for this game from Steam Workshop.', {}, []),
    'workshop_owned': ('List the connected account’s own Workshop items for this game. Check complete and more.',
                       PAGING, []),
    'subscription_progress': ('Read item states of a subscription batch. Use change_stop to halt between items.',
                              dict(request_id=TEXT), ['request_id']),
    'workshop_request': ('Queue CK3 Workshop creation or update for 30 minutes. Use publication_preview first. '
                         'Use change_request workshop_rights then workshop_send with separate human approvals. '
                         'Send includes automatic dependencies, Translation, selected versions and the prepared gallery image. '
                         'Read bundle.missing in workshop_status before any correction. '
                         'Requires saved SteamCMD auto-reconnect. Set include_cover=false if no local package cover. '
                         'Choose versions from workshop_versions. Unknown version tags trigger a public Steam lookup. '
                         'Defaults to private. Update requires the existing item ID. Never supply credentials.',
                         dict(id=TEXT,item=TEXT,title=dict(TEXT,maxLength=180),description=dict(TEXT,maxLength=8000),
                              language=TEXT,include_cover={'type':'boolean'},require_original={'type':'boolean'},
                              visibility=VISIBILITY,versions=VERSIONS),['id']),
    'workshop_status': ('Check pending, cancelled, expired, sending, unconfirmed or published and receipt URL. '
                        'Never retry an unconfirmed submission before checking Steam.',dict(request_id=TEXT),['request_id']),
    'workshop_cancel': ('Cancel a pending local request. Does not remove a Workshop item.',
                        dict(request_id=TEXT),['request_id']),
    'find_keys': ('Search keys and texts within discovered mods',dict(PAGING,**FILTER,ids=IDS),['query']),
    'selection_create': ('Remember exact keys and revision',dict(FILTER,id=TEXT,keys=IDS),['id']),
    'selection_rows': ('Read a saved selection if still current',dict(PAGING,selection_id=TEXT),['selection_id']),
    'translation_preview': ('Local planning only. For bulk external agents prefer translation_session_create '
                            'and translation_batch_next to avoid recomputing each page. Use openai for the configured '
                            'OpenAI-compatible endpoint, chatgpt for a subscription, external_llm for '
                            'agent_submit, glossary for offline matches. Exact glossary matches are staged first by default. '
                            'Set use_glossary=false to opt out. Inspect counts before starting. For LLMs, replace_service=true adds '
                            'unreviewed service translations to remaining rows and skips reuse for them. '
                            'Costs marked unknown may incur charges.' + PLAYSET_HELP,
        dict(FILTER,**PLAYSET,selection_id=TEXT,ids=IDS,provider=dict(TEXT,enum=[*PROVIDERS,'external_llm','glossary']),
             include_placeholders={'type':'boolean'},replace_service={'type':'boolean'},
             batch={'type':'integer','minimum':1,'maximum':adaptive.MAX_ROWS},
             adaptive={'type':'boolean'},
             context_window={'type':'integer','minimum':1024,'maximum':10000000},
             reserve_percent={'type':'integer','minimum':0,'maximum':60},
             model=TEXT,workers={'type':'integer','minimum':1,'maximum':8},web_pack={'type':'boolean'},
             response_tokens={'type':'integer','minimum':0,'maximum':128000},
             use_glossary={'type':'boolean'},use_memory={'type':'boolean'},use_external={'type':'boolean'},use_vanilla={'type':'boolean'},
             part_size={'type':'integer','minimum':1,'maximum':100000}),['provider']),
    'plan_rows': ('Inspect the revalidated plan. External agent plans return only outbound rows in submit order. '
                  'Use include_reused=true for the full review with local proposals, never for submit offsets.',
                  dict(PAGING,plan_id=TEXT,include_reused={'type':'boolean'}),['plan_id']),
    'jobs_list': ('List jobs and committed row counts. For MCP translations, requests counts provider '
                  'calls across runs. run_requests, planned_requests, request_id and rows_per_second '
                  'refer to the latest run. Null means unavailable.',dict(PAGING,id=TEXT),['id']),
    'job_rows': ('Read draft results, provenance and row_revision for draft_edit. A missing target '
                 'with failed=true has a recorded error.',
                 dict(PAGING,id=TEXT,job_id=TEXT),['id','job_id']),
    'glossary_list': ('Read active global and mod terms for a language pair. Use id and revision for changes.',
                      dict(PAGING,id=TEXT),['id']),
    'memory_lookup': ('Find a translation for a source string',{'id':TEXT,'key':TEXT},['id','key']),
    'instructions_get': ('Read default and effective LLM instructions for a mod and language pair.',
                         dict(id=TEXT),['id']),
    'memory_variants': ('List matching memory variants and exclusions for this mod and key.',
                        dict(PAGING,id=TEXT,key=TEXT),['id','key']),
}


CATALOG.update(translation_sessions.catalog(CATALOG['translation_preview'][1]))


def connection(game: str) -> dict:
    item = profile(game)
    root = Path(__file__).resolve().parents[2]
    frozen = getattr(sys, 'frozen', False)
    if not frozen and not (root/'ck3loc/__main__.py').is_file():
        raise ValueError('Не найден запускатель LexLoom')
    interpreter = Path(sys.executable)
    if frozen:
        root = interpreter.parent
    elif interpreter.name.lower()=='pythonw.exe':
        interpreter = interpreter.with_name('python.exe')
    if not interpreter.is_file():
        raise ValueError('Не найден консольный Python')
    args = [] if frozen else ['-m', 'ck3loc']
    config = dict(command=str(interpreter), args=[*args, 'mcp', '--game', game], cwd=str(root))
    config_text = json.dumps({'mcpServers':{'lexloom':config}},ensure_ascii=False,indent=2)
    from ck3loc.core.i18n import current_language
    language = current_language()
    instructions = {
        'ru': 'Настрой подключение lexloom в этом MCP-клиенте сейчас. Добавь или обнови только эту запись в родном формате клиента, сохрани остальные настройки. Проверь чтением без изменения модов и вывода их содержимого',
        'en': 'Set up lexloom in this MCP client now. Add or update only this entry in the native client format, preserving other settings. Run read-only checks without changing mods or displaying their contents',
        'es': 'Configura lexloom ahora en este cliente MCP. Añade o actualiza solo esta entrada en el formato del cliente y conserva los demás ajustes. Comprueba la conexión sin modificar los mods ni mostrar su contenido',
        'fr': 'Configure lexloom maintenant dans ce client MCP. Ajoute ou mets à jour uniquement cette entrée au format du client en conservant les autres réglages. Vérifie la connexion sans modifier les mods ni afficher leur contenu',
        'de': 'Richte lexloom jetzt in diesem MCP-Client ein. Ergänze oder aktualisiere nur diesen Eintrag im Format des Clients. Behalte alle anderen Einstellungen bei. Prüfe die Verbindung, ohne Mods zu ändern oder Inhalte anzuzeigen',
        'ko': '이 MCP 클라이언트에 lexloom을 지금 설정하세요. 기존 설정을 유지하고 클라이언트 형식에 맞게 이 항목만 추가하거나 갱신하세요. 모드를 변경하거나 내용을 표시하지 않고 연결을 확인하세요',
        'zh': '现在为此 MCP 客户端配置 lexloom。请按客户端原生格式仅添加或更新此项，保留其余设置。只读检查连接，不修改模组或显示模组内容',
    }
    compact = json.dumps({'mcpServers':{'lexloom':config}}, ensure_ascii=False, separators=(',', ':'))
    suffix = f' (initialize, tools/list, library_list). {item.name} ({game}) · stdio · {compact}'
    return dict(config=config,json=config_text,language=language,
                prompt=instructions.get(language, instructions['en'])+suffix,english=instructions['en']+suffix,
                tools=[dict(name=k,description=v[0]) for k,v in CATALOG.items()])


def check_connection(game: str) -> int:
    import subprocess

    cfg = connection(game)['config']
    requests = [('initialize',{}),('notifications/initialized',{}),('tools/list',{}),
                ('tools/call',dict(name='library_list',arguments={'limit':1}))]
    messages = [dict(jsonrpc='2.0',method=method,params=params,**({} if i==1 else {'id':i}))
                for i,(method,params) in enumerate(requests)]
    flags = [] if getattr(sys, 'frozen', False) else ['-X', 'utf8']
    proc = subprocess.run([cfg['command'], *flags, *cfg['args']],cwd=cfg['cwd'],
                          input=''.join(json.dumps(r)+'\n' for r in messages),timeout=15,
                          capture_output=True,encoding='utf-8',
                          creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if proc.returncode:
        raise ValueError('Не удалось запустить локальный MCP')
    init, catalog, listing = [json.loads(line)['result'] for line in proc.stdout.splitlines()]
    names = {t['name'] for t in catalog['tools']}
    if (init['serverInfo']['name']!='LexLoom' or names!=set(CATALOG)
            or json.loads(listing['content'][0]['text'])['game']!=game):
        raise ValueError('Ответ MCP не соответствует профилю')
    return len(names)


def _check(rule: dict, value) -> None:
    if rule['type']=='object':
        valid = isinstance(value,dict) and set(value)==set(rule['required'])
        if valid:
            for k,v in value.items():
                _check(rule['properties'][k],v)
    elif rule['type']=='boolean':
        valid = type(value) is bool
    elif rule['type']=='integer':
        valid = type(value) is int and rule['minimum'] <= value <= rule['maximum']
    elif rule['type']=='array':
        valid = isinstance(value,list) and rule['minItems'] <= len(value) <= rule['maxItems']
        if valid:
            for entry in value:
                _check(rule['items'],entry)
            if rule.get('uniqueItems'):
                valid = len(value)==len(set(value))
    else:
        valid = (isinstance(value,str) and len(value)<=rule.get('maxLength',512)
                 and (rule.get('minLength',1)==0 or value.strip()))
    if not valid or 'enum' in rule and value not in rule['enum']:
        raise ValueError('Invalid argument')


def _digest(obj) -> str:
    return hashlib.sha256(json.dumps(obj,sort_keys=True,ensure_ascii=False).encode()).hexdigest()


def _scope(library):
    store = library.cache/'index'/library.profile.id/'selections.sqlite3'
    store.parent.mkdir(parents=True,exist_ok=True)
    identity = _digest([library.profile.id,library.source,library.target,
                        [(str(path),source) for path,source in library.roots]])
    return store,identity


def _object(library, kind, value=None, token=None):
    store,identity = _scope(library)
    with closing(sqlite3.connect(store)) as con, con:
        con.execute('CREATE TABLE IF NOT EXISTS objects(id TEXT PRIMARY KEY,scope TEXT,kind TEXT,created REAL,payload TEXT)')
        con.execute("DELETE FROM objects WHERE created<? AND kind!='decision'",(time.time()-86400,))
        if value is not None:
            token = uuid.uuid4().hex
            con.execute('INSERT INTO objects VALUES(?,?,?,?,?)',
                        (token,identity,kind,time.time(),json.dumps(value)))
            return token
        item = con.execute('SELECT payload FROM objects WHERE id=? AND scope=? AND kind=?',
                           (token,identity,kind)).fetchone()
        if not item:
            raise ValueError('Selection unavailable')
        return json.loads(item[0])


def _row(line):
    return dict(key=line.key,text=line.text,target=line.target,category=line.category,origin=line.origin,
                method=line.method,model=line.model,
                provider=line.provider,review=line.review,file=line.file,line=line.line)


def matches_text(line, query: str) -> bool:
    return not query or query in (line.key+' '+line.text+' '+line.target).casefold()


def _selection_digest(mid: str, view: ProjectView, lines: list[Line]) -> str:
    return _digest([mid, view.snapshot.revision, view.linked, view.linked_revision,
                    [(r.key, r.baseline) for r in lines]])


class SelectionChanged(ValueError):
    """The displayed source, link, or translation is no longer current."""


def _store_selection(library: Library, mid: str, lines: list[Line], digest: str) -> str:
    if not lines:
        raise ValueError('Empty selection')
    return _object(library, 'selection', dict(id=mid, fingerprint=digest, keys=[r.key for r in lines]))


def save_selection(library: Library, mid: str, view: ProjectView, marked: dict[str, Line]) -> str:
    """Freeze displayed rows in project order. Preview checks disk and DB independently."""
    lines = [r for r in view.lines if marked.get(r.key) == r]
    if len(lines) != len(marked):
        raise SelectionChanged('Selection changed')
    return _store_selection(library, mid, lines, _selection_digest(mid, view, lines))


def _service_line(line: Line) -> bool:
    from ck3loc.core.provenance import replaceable_service
    return replaceable_service(dict(origin_kind=line.origin, provider=line.provider,
                                    status=line.review, target_text=line.target))


def _selected(library, args, preview=False, scope=None, installed=None):
    saved = None
    ids = args.get('ids') or ([args['id']] if 'id' in args else [])
    if 'selection_id' in args:
        if ids or 'query' in args or 'group' in args:
            raise ValueError('Cannot change a saved selection')
        saved = _object(library,'selection',token=args['selection_id'])
        ids = [saved['id']]
    if scope:
        info, available, views = scope
        if saved and (saved['id'] not in available or saved['id'] in info['patches']):
            raise SelectionChanged('Selection changed')
        wanted = set(ids) if ids else set(available)
        ids = [mid for mid in info['positions'] if mid in wanted and mid not in info['patches']]
    if preview and not ids:
        raise ValueError('Explicit selection or mod IDs required')
    if not scope:
        available = installed[0] if installed else {m.mod_id:m for m in library.iter_mods()}
    selected = set(saved['keys'] if saved else args.get('keys',[]))
    group = args.get('group','remaining' if preview and not saved else 'all')
    replace_service = args.get('replace_service', False)
    if replace_service:
        from ck3loc.core.provenance import LLM_PROVIDERS
        if not preview or args.get('provider') not in LLM_PROVIDERS or group != 'remaining' or selected or saved:
            raise ValueError('Service replacement requires remaining scope and an LLM')
    query = args.get('query','').casefold()
    with library.batch() as reader:
        for mid in ids or sorted(available):
            if mid not in available:
                raise ValueError('Unknown mod')
            mod = available[mid]
            loaded = views[mid] if scope else installed[1][mid] if installed else None
            snap = loaded.snapshot if loaded else reader.read(mod.path)
            if not snap.complete:
                raise ValueError('Incomplete index')
            if args.get('use_external', True):
                view = loaded or installed_view(reader,mod,snap,available)
            else:
                view = project_view(mid,snap)
            include = args.get('include_placeholders', True) or group=='placeholder' or bool(selected)
            lines = [r for r in view.lines if (r.matches(group) or (replace_service and _service_line(r)))
                     and (not replace_service or (r.review not in ('manual','reviewed','approved') and r.origin != 'manual'))
                     and (not selected or r.key in selected)
                     and (include or r.category!='placeholder')
                     and matches_text(r,query)]
            if selected and len(lines)!=len(selected):
                raise SelectionChanged('Selection changed')
            fingerprint = _selection_digest(mid, view, lines)
            if saved and saved['fingerprint']!=fingerprint:
                raise SelectionChanged('Selection changed')
            yield mod,view,lines,fingerprint


def _project_rows(con, mid, library, pid, args, name, offset, limit):
    if name=='glossary_list':
        from ck3loc.core.glossary_seed import enabled_term_filter
        query = f"""SELECT id,source_term,target_term,mode,level,mod_id,origin,note FROM glossary_terms
                    WHERE source_lang=? AND target_lang=? AND (level='global' OR (level='mod' AND mod_id=?))
                    {enabled_term_filter()} ORDER BY id"""
        params = (library.source,library.target,mid)
    elif name=='jobs_list':
        # Bound the result aggregation to the visible page, including empty discarded jobs.
        query = """WITH recent AS (
                       SELECT rowid AS seq,id,provider,model,state,created_at,
                              CASE WHEN json_valid(options) THEN options END AS metadata
                       FROM translation_jobs WHERE project_id=? ORDER BY rowid DESC LIMIT ? OFFSET ?)
                   SELECT j.id,j.provider,j.model,j.state,j.created_at,
                          json_extract(j.metadata,'$.mcp_progress.request_id') AS request_id,
                          json_extract(j.metadata,'$.mcp_progress.requests') AS requests,
                          json_extract(j.metadata,'$.mcp_progress.run_requests') AS run_requests,
                          json_extract(j.metadata,'$.mcp_progress.planned_requests') AS planned_requests,
                          json_extract(j.metadata,'$.mcp_progress.rows_per_second') AS rows_per_second,
                          COUNT(r.key) AS total, SUM(COALESCE(r.target_text,'')<>'') AS ready,
                          SUM(COALESCE(r.error,'')<>'') AS errors
                   FROM recent j LEFT JOIN job_results r ON r.job_id=j.id GROUP BY j.seq ORDER BY j.seq DESC"""
        rows = [dict(row) for row in con.execute(query, (pid,limit,offset))]
        for row in rows:
            row['remaining'] = row['total'] - row['ready']
        return rows
    else:
        query = """SELECT r.key,r.source_text,r.target_text,r.applied,r.provenance,
                          COALESCE(r.error,'')<>'' AS failed FROM job_results r
                   JOIN translation_jobs j ON j.id=r.job_id WHERE j.project_id=? AND j.id=? ORDER BY r.key"""
        params = (pid,args['job_id'])
    rows = [dict(row) for row in con.execute(query+' LIMIT ? OFFSET ?',(*params,limit,offset))]
    if name=='job_rows':
        from .chat_drafts import describe
        for row in rows:
            failed = bool(row.pop('failed'))
            row.update(describe(args['job_id'], row), failed=failed)
    if name=='glossary_list':
        from .chat_terms import revision
        for row in rows:
            row['revision'] = revision(library,'glossary',row)
    return rows


def execute(library: Library, name: str, args: dict, *, client: str = 'CLI', delegation=None) -> dict:
    if name not in CATALOG or not isinstance(args,dict):
        raise ValueError('Unknown operation')
    _, props, required = CATALOG[name]
    if args.keys()-props.keys() or set(required)-args.keys():
        raise ValueError('Invalid arguments')
    for key,value in args.items():
        _check(props[key],value)
    if name.startswith(('translation_session_', 'translation_batch_')):
        return translation_sessions.execute(library, name, args)
    if name.startswith('assignment_'):
        if not delegation:
            raise PermissionError('Missing host delegation')
        from .assignment import progress
        return progress(delegation.execute(library, name), **args)
    if name in chat_settings.CATALOG:
        return chat_settings.read(library,name,args)
    if name in term_exchange.CATALOG:
        return term_exchange.execute(library, name, args)
    if name == 'providers_list':
        from .chat_providers import catalog
        return catalog(library)
    if name == 'publication_file':
        from .chat_publication import read
        return read(library, args)
    if name in EXCHANGE_CATALOG:
        from .chat_exchange import execute as exchange_execute
        return exchange_execute(library, name, args)
    if name in ('row_history','row_validate','key_references'):
        return chat_editor.read(library,name,args)
    if name in ('instructions_get','memory_variants'):
        from .chat_reuse import run
        return run(library,name,args)
    if name == 'service_removal_preview':
        from .chat_removal import run
        return run(library, args)
    offset,limit = args.get('offset',0),args.get('limit',100)
    if name=='diagnostics':
        from .diagnostics import inspect
        report = inspect(library,args['id'])
        report['rows'] = [{k:v for k,v in row.items() if k!='baseline'}
                          for row in report['rows'][offset:offset+limit]]
        return report
    if name=='outputs_verify':
        from .output_recovery import verify
        return verify(library,args['id'])
    if name=='change_log':
        from .chat_changes import journal
        return journal(library,args.get('client'),offset,limit)
    if name=='collection_patch_plan':
        from .playset_changes import preview
        return preview(library,args)
    if name in ('change_request','change_status','change_stop','change_plan','change_review'):
        from . import chat_changes
        if name=='change_request':
            return chat_changes.request(library,args,client)
        if name in ('change_plan','change_review'):
            data = chat_changes.status(library,args['request_id'])
            if data['state']!='pending':
                return data
            return chat_changes.review(library,args['request_id'])
        if name=='change_stop':
            return chat_changes.stop(library,args['request_id'],client)
        return chat_changes.status(library,args['request_id'])
    if name in ('collection_discover','collection_members'):
        from .collection import playsets
        return playsets(library,args,offset,limit,members=name=='collection_members')
    if name == 'workshop_session':
        from .chat_steam_session import read
        return read()
    if name=='workshop_installation':
        from .chat_subscription import installation
        return installation(library,args['item'],args.get('wait_seconds',0))
    if name == 'workshop_versions':
        from ck3loc.infra import steam_catalog
        return dict(game=library.profile.id, versions=steam_catalog.versions(int(library.profile.app_id)))
    if name == 'workshop_item':
        from .chat_metadata import inspect
        return inspect(library, args['item'])
    if name == 'workshop_owned':
        from .chat_workshop_owned import owned
        return owned(library, offset, args.get('limit', 50))
    if name == 'subscription_progress':
        from .subscription_batch import progress
        return progress(library, args['request_id'])
    if name=='workshop_search':
        from .collection import search_page
        return search_page(library,args['ids'],offset,args.get('limit',5),
                           playset_id=args.get('playset_id',''), verify_ownership=args.get('verify_ownership',False))
    if name == 'patch_candidates':
        from .collection import candidate_page
        return candidate_page(library,args,offset,limit)
    if name.startswith('workshop_'):
        from . import workshop_requests
        if name == 'workshop_jobs':
            return workshop_requests.listing(library, offset, limit, active_only=args.get('active_only', False))
        if name=='workshop_request':
            return workshop_requests.create(library,args,client)
        return workshop_requests.status(library,args['request_id'],cancel=name=='workshop_cancel')
    if name=='ck3_game_coverage':
        from .game_audit import last_launch
        return last_launch(library)
    if name=='collection_report':
        from .collection import report, scoped_views
        if 'plan_id' in args:
            saved = _object(library,'plan',token=args['plan_id'])
            if args.keys() & {'ids', *PLAYSET} or 'coverage' not in saved:
                raise ValueError('Provide only a recent plan')
            return report(library,list(saved['coverage']),offset,limit,before=saved['coverage'],
                          scope=scoped_views(library,saved['args']))
        return report(library,args.get('ids'),offset,limit,scope=scoped_views(library,args))
    if name in ('agent_submit','agent_inbox','agent_review'):
        from . import inbox
        if name=='agent_review':
            rows, data = inbox.inspect(library,args['receipt'])
            return dict(game=library.profile.id,source=library.source,target=library.target,
                        plan_id=data['plan_id'],total=data['total'],received=len(rows),offset=offset,
                        rows=rows[offset:offset+limit])
        if name == 'agent_submit':
            return inbox.submit(library, **args, delegation=delegation)
        return inbox.pending(library,offset,limit)
    if name=='records_list':
        result = records(library,args['section'],args.get('query',''),offset,limit,args.get('parent',''))
        if args['section'] in ('glossary','candidates'):
            from .chat_terms import revision
            for row in result['rows']:
                row['revision'] = revision(library,args['section'],row)
        return result
    if name=='plan_rows':
        return preview_rows(library,args['plan_id'],offset,limit,include_reused=args.get('include_reused',False))
    if name=='translation_preview':
        plan = _plan(library,args)
        coverage = {p['id']:dict(summary=p['summary'],requests=p['requests']) for p in plan['projects']}
        token = _object(library,'plan',dict(args=args,digest=_digest(plan),coverage=coverage))
        return dict(plan,plan_id=token)
    if name in ('library_refresh','index_status'):
        from .index_maintenance import read
        return read(library, name, args)
    if name == 'local_recovery':
        from .local_installation import recovery
        return recovery(library, offset, limit)
    if name in ('mod_rows','library_list'):
        return page(library,args.get('id'),offset,limit,filters=args)
    game = library.profile.id
    result = dict(game=game,source=library.source,target=library.target)
    if name in ('patch_compare','publication_preview'):
        from . import publication
        mods = {m.mod_id:m for m in library.iter_mods()}
        mid = args['id']
        if mid not in mods:
            raise ValueError('Unknown mod')
        mod = mods[mid]
        with library.batch() as reader:
            source = reader.read(mod.path)
            if not source.complete:
                raise ValueError('Incomplete index')
            if name=='patch_compare':
                peer = args['patch']
                if peer==mid or peer not in mods:
                    raise ValueError('Unknown patch')
                patch = reader.read(mods[peer].path)
                if not patch.complete:
                    raise ValueError('Incomplete index')
                data = compare_patch(source,patch,args.get('group','all'),args.get('query',''),args.get('page',0))
                return dict(result,id=mid,patch=peer,**data)
            if name=='publication_preview':
                from .chat_publication import describe as describe_draft
                from .workshop_requests import VISIBILITY
                from .workshop import metadata_plan
                view = project_view(mid,source)
                rows = publication.owned(view)
                draft = publication.load(library,mod)
                language = draft['language']
                return dict(result,id=mid,revision=source.revision,owned=len(rows),offset=offset,
                            eligible=view.summary['eligible'],item=draft['id'],language=language,
                            metadata=metadata_plan(mid,draft.get('requireOriginal',True),draft.get('versions',[])) if game=='ck3' else {},
                            require_original=draft.get('requireOriginal', True),
                            visibility=next((k for k,v in VISIBILITY.items() if v==draft.get('visibility')),None),
                            title=draft['pages'][language]['title'],
                            **describe_draft(library, mod, draft),
                            keys=[k for k,_ in rows[offset:offset+limit]])
    if name in ('selection_create','selection_rows','find_keys'):
        rows = []
        total = 0
        for mod,view,lines,digest in _selected(library,args):
            if name=='selection_create':
                token = _store_selection(library, mod.mod_id, lines, digest)
                return dict(result,selection_id=token,total=len(lines),revision=view.snapshot.revision)
            for line in lines:
                if offset <= total < offset+limit:
                    rows.append(dict(_row(line),id=mod.mod_id))
                total += 1
        return dict(result,total=total,offset=offset,rows=rows)

    path = db.database_path(game)
    con = sqlite3.connect(path.as_uri()+'?mode=ro',uri=True) if path.is_file() else None
    try:
        if con:
            con.row_factory = sqlite3.Row
        for mod,view,lines,digest in _selected(library,args):
            mid = mod.mod_id
            project = con and con.execute("""SELECT id FROM translation_projects
                WHERE mod_id=? AND source_lang=? AND target_lang=?""",
                (mid,library.source,library.target)).fetchone()
            pid = project[0] if project else 0
            if name=='project_info':
                from .references import project_info
                return project_info(library, mod, view, describe(mod, view.snapshot))
            if name in ('jobs_list','job_rows','glossary_list'):
                rows = _project_rows(con,mid,library,pid,args,name,offset,limit) if con else []
                return dict(result,id=mid,offset=offset,rows=rows)
            if name=='memory_lookup':
                lines = [r for r in lines if r.key==args['key']]
                if not lines:
                    raise ValueError('Unknown key')
                line = lines[0]
                hit = _memory(con,library,pid,line)
                return dict(result,key=line.key,translation=hit['target_text'] if hit else None,
                            origin=hit['origin_kind'] if hit else None)
        raise ValueError('Unknown mod')
    finally:
        if con:
            con.close()


def _memory(con, library, pid, line):
    return con and tm_lookup_variant(con,library.source,library.target,line.text,
                                     project_id=pid,key=line.key,allow_unreviewed_service=False)


def preview_rows(library: Library, plan_id: str, offset: int = 0, limit: int = 50, *, include_reused=False) -> dict:
    saved = _object(library,'plan',token=plan_id)
    if 'args' not in saved:
        raise ValueError('Refresh plan')
    rows = []
    args = saved['args']
    outbound_only = not include_reused and args['provider']=='external_llm'
    plan = _plan(library,args,rows,offset,limit,outbound_only=outbound_only)
    if _digest(plan)!=saved.get('digest'):
        raise ValueError('Plan changed')
    return dict(game=library.profile.id,plan_id=plan_id,total=plan['outbound' if outbound_only else 'total'],reused=plan['reused'],rows=rows,offset=offset)


def _game_translations(library: Library) -> dict[str,str]:
    from dataclasses import replace
    if not library.vanilla:
        raise ValueError('Не найдена папка игры для подстановки строк')
    lookup = {}
    for folder in library.vanilla:
        reader = replace(library,roots=((folder.parent,'local'),),vanilla=())
        snapshot = reader.read(folder)
        if not snapshot.complete:
            raise ValueError('Не удалось проверить файлы игры')
        for row in snapshot.rows:
            if row.target and row.text:
                # Ambiguous translations require a human decision.
                if lookup.setdefault(row.text,row.target)!=row.target:
                    lookup[row.text] = ''
    return lookup


def _plan(library, args, page_rows=None, offset=0, limit=0, *, outbound_only=False):
    from .service_plan import account_ref, billing
    provider = args['provider']
    if provider not in PROVIDERS and provider not in ('external_llm','glossary'):
        raise ValueError('Unknown provider')
    if args.get('model') and provider not in ('openai','claude','chatgpt','external_llm'):
        raise ValueError('Этот провайдер не поддерживает выбор модели')
    from .collection import scoped_views
    scope = scoped_views(library, args)
    terms = installed = None
    if provider=='glossary' or args.get('use_glossary',True):
        from .term_index import TermIndex, installed_views
        installed = scope[1:] if scope else installed_views(library)
        terms = TermIndex(library,installed[1])
    limit_batch = PROVIDERS[provider].batch_size if provider in PROVIDERS else 1000
    auto = args.get('adaptive',False)
    if auto and provider not in adaptive.MODELS:
        raise ValueError('Adaptive batches require a direct LLM')
    if auto or provider == 'external_llm':
        limit_batch = adaptive.MAX_ROWS
    packed = args.get('web_pack',False)
    if packed:
        from ck3loc.providers import web_pack
        if not provider.endswith('_free'):
            raise ValueError('Группировка доступна для встроенных веб-переводчиков')
        limit_batch = web_pack.MAX_ROWS
    batch = min(args.get('batch',1000 if provider=='external_llm' else limit_batch),limit_batch)
    part = args.get('part_size',500)
    cfg = settings.load()
    worker_limit = getattr(PROVIDERS.get(provider),'max_workers',8) or 8
    if packed:
        worker_limit = getattr(PROVIDERS[provider],'packed_workers',worker_limit)
    workers = args.get('workers',cfg.get('translate_workers',1))
    pause = cfg.get('translate_pause',0)
    if type(workers) is not int or not 1 <= workers <= 8 or type(pause) not in (int,float) or not 0 <= pause <= 600:
        raise ValueError('Invalid translation defaults')
    workers = min(workers,worker_limit)
    if provider=='external_llm':
        workers = 1
    if args.get('response_tokens') and provider not in ('openai','claude','external_llm','chatgpt'):
        raise ValueError('Провайдер не поддерживает настройку лимита ответа')
    vanilla = _game_translations(library) if provider!='glossary' and args.get('use_vanilla') else {}
    result = dict(game=library.profile.id,source=library.source,target=library.target,
                  provider=provider,batch=batch,part_size=part,projects=[],requests=0,parts=0,web_pack=packed,
                  total=0,cost=None,reused=0,glossary=0,after_glossary=0,use_glossary=terms is not None,vanilla=args.get('use_vanilla',False),
                  model=(args.get('model') or '').strip() or (cfg.get(provider+'_model') or '').strip()
                        or getattr(PROVIDERS.get(provider), 'default_model', ''),
                  workers=workers,request_pause=pause,response_tokens=args.get('response_tokens',0),
                  use_memory=args.get('use_memory',True),use_external=args.get('use_external',True),
                  outbound=0,characters=0,bytes=0,
                  connection_hash=_digest([cfg.get(provider+suffix) for suffix in
                                           ('_base_url','_folder_id','_account_id')]))
    if auto:
        result.update(adaptive=True, context_window=args.get('context_window',32768),
                      reserve_percent=args.get('reserve_percent',20))
    if args.get('replace_service'):
        result['replace_count'] = 0
    if provider == 'openai':
        from ck3loc.providers.presets import endpoint
        result['base_url'] = endpoint(cfg.get('openai_base_url'))
    path = db.database_path(library.profile.id)
    con = sqlite3.connect(path.as_uri()+'?mode=ro',uri=True) if path.is_file() else None
    try:
        if con:
            con.row_factory = sqlite3.Row
            con.execute('BEGIN')
        if scope:
            result['playset'] = scope[0]
        for mod,view,lines,digest in _selected(library,args,True,scope,installed):
            mid = mod.mod_id
            project = con and con.execute("""SELECT id,write_mode FROM translation_projects
                WHERE mod_id=? AND source_lang=? AND target_lang=?""",
                (mid,library.source,library.target)).fetchone()
            pid = project[0] if project else 0
            drafts = {}
            if pid and args.get('reuse_drafts'):
                for saved in con.execute("""
                    SELECT r.key,r.source_text,r.target_text,r.baseline,r.provenance,j.id
                    FROM translation_jobs j JOIN job_results r ON r.job_id=j.id
                    WHERE j.project_id=? AND j.state IN ('draft','completed','partially_applied','failed','paused','stopped')
                      AND r.applied=0 AND r.target_text<>'' AND COALESCE(r.error,'')=''
                      AND json_valid(r.provenance) AND json_extract(r.provenance,'$.origin_kind')='llm'
                    ORDER BY j.rowid DESC""",(pid,)):
                    key = saved['key'],saved['source_text'],saved['baseline']
                    prev = drafts.setdefault(key,saved)
                    if prev and prev['target_text'] != saved['target_text']:
                        drafts[key] = None
            outbound, reused = [], []
            after_glossary = 0
            for line in lines:
                if line.category=='technical':
                    continue
                pos = (result['outbound']+len(outbound) if outbound_only
                       else result['total']+len(outbound)+len(reused))
                replacing = args.get('replace_service') and _service_line(line)
                match = terms.lookup(mid,line) if terms and not replacing else None
                if match:
                    donor = installed[0].get(match['donor'])
                    match['donor_name'] = donor.name if donor else match['donor']
                    reused.append(match)
                    if not outbound_only and page_rows is not None and offset <= pos < offset+limit:
                        page_rows.append(dict(_row(line),id=mid,name=mod.name,route='glossary',
                                              proposed=match['target'],donor=match['donor'],donor_name=match['donor_name'],
                                              reuse_provider=match['provider'],reuse_origin=match['origin'],
                                              reuse_model=match.get('model','')))
                    continue
                after_glossary += 1
                if provider=='glossary':
                    continue
                if replacing:
                    result['replace_count'] += 1
                hit = _memory(con,library,pid,line) if result['use_memory'] and not replacing else None
                if args.get('replace_service') and hit and hit['origin_kind']=='service':
                    hit = None
                draft = None
                if (drafts and not hit and not replacing and line.matches('remaining')
                        and line.origin!='manual' and line.review not in ('manual','approved','reviewed')):
                    draft = drafts.get((line.key,line.text,line.baseline))
                    if draft:
                        provenance = json.loads(draft['provenance'])
                        hit = dict(target_text=draft['target_text'],provider=provenance['provider'],origin_kind='llm')
                game_text = None if replacing else vanilla.get(line.text)
                from_game = not hit and bool(game_text)
                if from_game:
                    hit = dict(target_text=game_text,provider='vanilla',origin_kind='vanilla')
                if (hit and hit['target_text'].strip() and hit['target_text']!=line.target
                        and not placeholder(line.text,hit['target_text'], key=line.key, file=line.file,
                                            game=line.scope[0], english_to_russian=line.scope[2:]==('english','russian'))
                        and not validate_translation(line.text,hit['target_text'])):
                    reused.append(dict(key=line.key,provider=hit['provider'],origin=hit['origin_kind'],
                                       target=hit['target_text']))
                    route = 'draft' if draft else 'vanilla' if from_game else 'memory'
                    if draft:
                        reused[-1].update(model=provenance.get('model',''),job=draft['id'])
                    reused[-1]['method'] = route
                else:
                    outbound.append(line.key)
                    result['characters'] += len(line.text)
                    result['bytes'] += len(line.text.encode())
                    route = 'export' if provider=='external_llm' else 'provider'
                if (page_rows is not None and offset <= pos < offset+limit
                        and (not outbound_only or route=='export')):
                    row = dict(_row(line),id=mid,name=mod.name,route=route)
                    if route in ('memory','vanilla','draft'):
                        if draft:
                            row.update(reuse_model=provenance.get('model',''),draft_job=draft['id'],
                                       draft_method=provenance.get('method','draft'))
                        row.update(proposed=hit['target_text'],donor=hit['provider'],
                                   reuse_provider=hit['provider'],reuse_origin=hit['origin_kind'])
                    page_rows.append(row)
            n = len(outbound)
            requests = 0 if provider=='external_llm' else (n+batch-1)//batch
            if packed:
                texts = {line.key:line.text for line in lines}
                requests = sum(1 for _ in web_pack.batches(sorted(outbound),batch,texts.__getitem__,provider=provider))
            parts = (n+part-1)//part
            guidance = instructions.read(con,pid) if con and pid else cfg.get('llm_instructions') or ''
            if auto:
                texts = {line.key:line.text for line in lines}
                requests = sum(1 for _ in adaptive.batches(sorted(outbound),batch,texts.__getitem__,
                                                           result,adaptive.estimate(guidance)))
            donors = {}
            for hit in reused:
                if hit['method']=='glossary':
                    group = donors.setdefault(hit['donor'],dict(name=hit['donor_name'],count=0))
                    group['count'] += 1
            matches = sum(group['count'] for group in donors.values())
            result['glossary'] += matches
            result['after_glossary'] += after_glossary
            result['projects'].append(dict(id=mid,name=mod.name,keys=outbound,reused=reused,glossary=matches,donors=donors,
                revision=digest,requests=requests,parts=parts,after_glossary=after_glossary,
                summary=view.summary,write=project[1] if project else cfg['write_mode'],
                guidance=guidance if provider in ('openai','claude','chatgpt','external_llm') else '',
                instructions_hash=_digest(guidance)))
            if scope:
                result['projects'][-1]['position'] = scope[0]['positions'][mid]
            result['requests'] += requests
            result['parts'] += parts
            result['total'] += n+len(reused)
            result['reused'] += len(reused)
            result['outbound'] += n
        if provider == 'chatgpt':
            result['account_ref'] = account_ref(cfg.get('chatgpt_account') or '')
        result.update(billing(provider, result['requests']))
        result['may_split_incomplete_batches'] = bool(result['requests'] and batch > 1)
        return result
    finally:
        if con:
            con.close()
