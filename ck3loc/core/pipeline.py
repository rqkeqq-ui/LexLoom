"""Конвейер встроенного перевода: ваниль → память переводов → API.

Каждая строка проходит защиту игровых кодов до провайдера и валидацию
после; строки с повреждёнными кодами не сохраняются.
"""

from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from .bundle import key_type
from .glossary_seed import load_glossary, relevant_glossary
from .ops import ProjectContext
from .scanner import semantic_hash
from .status import MACHINE
from .store import tm_lookup_variant
from .jobs import CancellationToken, create_job, stage_result, unit_value
from ck3loc.providers.base import ProviderIncomplete, ProviderPaused, ProviderThrottled
from .tokens import nothing_to_translate, protect, restore, validate_translation
from .vanilla import load_vanilla_index


@dataclass
class TranslateStats:
    job_id: str = ''
    state: str = 'draft'
    total: int = 0
    from_vanilla: int = 0
    from_memory: int = 0
    from_api: int = 0
    failed: list[tuple[str, str]] = field(default_factory=list)  # (key, причина)

    @property
    def translated(self) -> int:
        return self.from_vanilla + self.from_memory + self.from_api


MAX_WORKERS = 8  # одновременных запросов к переводчику
# Артикли названий титулов (*_article): в ванили ключи строчные («the »),
# в модах часто «The ». Для них — поиск без учёта регистра.
_ARTICLES = frozenset({'the', 'a', 'an'})


def vanilla_hit(lookup: dict[str, str], text: str) -> str | None:
    """Перевод из ванили CK3: точное совпадение, а для одного артикля — и без учёта регистра."""
    hit = lookup.get(text)
    if hit is None and text.strip().lower() in _ARTICLES:
        word = text.strip().lower()
        for variant in (text.lower(), word + ' ', word):
            hit = lookup.get(variant)
            if hit is not None:
                break
    return hit


def wait_pause(seconds: float, cancellation: CancellationToken) -> bool:
    """Пауза между волнами запросов; True — если за это время нажали «Остановить»."""
    deadline = time.monotonic() + seconds
    while (left := deadline - time.monotonic()) > 0:
        if cancellation.cancelled:
            return True
        time.sleep(min(0.2, left))
    return cancellation.cancelled


_VANILLA_LOCK = threading.Lock()
_VANILLA_CACHE: dict[tuple, dict[str, str]] = {}


def build_vanilla_lookup(source_lang: str, target_lang: str) -> dict[str, str]:
    """EN-текст → официальный RU-текст (через общий ключ ванили).

    Разбор ванили занимает секунды, поэтому результат кешируется на время
    работы программы (ключ включает папку игры). Словарь только читают.
    """
    from .vanilla import find_ck3_game_dir

    key = (source_lang, target_lang, str(find_ck3_game_dir() or ''))
    with _VANILLA_LOCK:
        cached = _VANILLA_CACHE.get(key)
        if cached is not None:
            return cached
        src = load_vanilla_index(source_lang)
        tgt = load_vanilla_index(target_lang)
        lookup: dict[str, str] = {}
        for _key, s_val in src.items():
            t_val = tgt.get(_key)
            if t_val and s_val.strip():
                lookup.setdefault(s_val, t_val)
        _VANILLA_CACHE[key] = lookup
        return lookup


def vanilla_lookup_ready(source_lang: str, target_lang: str) -> bool:
    from .vanilla import find_ck3_game_dir

    return (source_lang, target_lang, str(find_ck3_game_dir() or '')) in _VANILLA_CACHE


@dataclass
class EstimateResult:
    rows: int = 0
    covered_by_vanilla: int = 0
    covered_by_memory: int = 0
    chars_to_api: int = 0


def estimate(
    ctx: ProjectContext,
    rows: list[dict],
    vanilla_lookup: dict[str, str] | None = None,
) -> EstimateResult:
    """Смета до запуска: что закроется бесплатно, что пойдёт в API."""
    vl = vanilla_lookup if vanilla_lookup is not None else build_vanilla_lookup(
        ctx.project["source_lang"], ctx.project["target_lang"]
    )
    est = EstimateResult(rows=len(rows))
    for row in rows:
        text = row["source"]
        if text in vl:
            est.covered_by_vanilla += 1
        elif tm_lookup_variant(ctx.conn, ctx.project["source_lang"],
                       ctx.project["target_lang"], text):
            est.covered_by_memory += 1
        else:
            est.chars_to_api += len(text)
    return est


def preview_prompts(ctx: ProjectContext, rows: list[dict], provider: str, size: int) -> list[str]:
    """Render outbound batches without instantiating a credentialed provider."""
    from .instructions import read
    from ck3loc.providers.llm import _SYSTEM, _build_user_prompt

    if provider not in ('openai','claude','chatgpt'):
        return []
    project = ctx.project
    pair = project['source_lang'],project['target_lang']
    terms = load_glossary(ctx.conn,project['mod_id'],*pair)
    guidance = read(ctx.conn,ctx.project_id)
    pending = [row for row in rows if not row.get('reuse')]
    result = []
    for start in range(0,len(pending),size):
        batch = pending[start:start+size]
        glossary = relevant_glossary(terms,[row['source'] for row in batch])
        values = [(protect(r['source']).text,key_type(r['key'])) for r in batch]
        included = [(text,kind) for text,kind in values if not nothing_to_translate(text)]
        if not included:
            continue
        texts, kinds = zip(*included)
        if provider == 'chatgpt':
            from ck3loc.providers.chatgpt import ChatGPTProvider
            result.append(ChatGPTProvider.prompt(texts,*pair,glossary,kinds,guidance))
        else:
            result.append(_SYSTEM+'\n\n'+_build_user_prompt(texts,*pair,glossary,kinds,guidance))
    return result


def translate_rows(
    ctx: ProjectContext,
    rows: list[dict],
    provider,
    progress_cb=None, metrics_cb=None,
    vanilla_lookup: dict[str, str] | None = None,
    *, cancellation: CancellationToken | None = None,
    job_id: str | None = None, retranslate: bool = False,
    use_vanilla: bool = True, use_memory: bool = True,
    allow_service_memory: bool | None = None, rows_per_request: int | None = None,
    workers: int = 1, request_pause: float = 0.0, before_request=None, live_rows=None,
) -> TranslateStats:
    """Translate into a durable draft; active units change only after Apply.

    workers — сколько запросов отправлять одновременно; request_pause — пауза
    в секундах между волнами запросов (для бесплатных тарифов с лимитом частоты).
    """
    if rows_per_request is not None and rows_per_request <= 0:
        raise ValueError('Request batch size must be positive')
    if isinstance(workers, bool) or not 1 <= int(workers) <= MAX_WORKERS:
        raise ValueError(f'Parallel requests must be between 1 and {MAX_WORKERS}')
    if request_pause is None or float(request_pause) < 0:
        raise ValueError('Pause between requests must not be negative')
    # Провайдер может ограничить параллельность (бесплатный Google — один запрос за раз).
    workers = min(int(workers), int(getattr(provider, 'max_workers', MAX_WORKERS) or MAX_WORKERS))
    request_pause = float(request_pause)
    cancellation = cancellation or CancellationToken()
    stats = TranslateStats(total=len(rows))
    from . import instructions
    guidance = instructions.read(ctx.conn,ctx.project_id) if provider.info.name in ('openai','claude','chatgpt') else ''
    source_lang = ctx.project["source_lang"]
    target_lang = ctx.project["target_lang"]
    mod_id = ctx.project["mod_id"]
    vl = vanilla_lookup if vanilla_lookup is not None else build_vanilla_lookup(
        source_lang, target_lang
    )
    glossary = load_glossary(ctx.conn, mod_id, source_lang, target_lang)
    model = provider.options.get('model', '') if hasattr(provider, 'options') else ''
    options = dict(retranslate=retranslate, use_vanilla=use_vanilla, use_memory=use_memory,
                   allow_service_memory=allow_service_memory, rows_per_request=rows_per_request,
                   workers=workers, request_pause=request_pause)
    if job_id is None:
        job_id = create_job(ctx, rows, provider.info.name, model, options)
    job = ctx.conn.execute('SELECT * FROM translation_jobs WHERE id=?', (job_id,)).fetchone()
    if not job or job['project_id'] != ctx.project_id or job['state'] == 'discarded':
        raise ValueError('Invalid or discarded translation job')
    stats.job_id = job_id
    import json
    original = json.loads(job['options'] or '{}')
    for field in ('service_ref', 'base_url', 'adaptive', 'context_window', 'reserve_percent'):
        if field in original:
            options[field] = original[field]
    if original.get('queue_mode'):
        options.update(queue_mode=original['queue_mode'],revision=original.get('revision',''))
    options['account'] = getattr(provider, 'registration', '')
    if getattr(provider,'options',{}).get('web_pack'):
        options['web_pack'] = True
    if getattr(provider,'options',{}).get('response_tokens'):
        options['response_tokens'] = provider.options['response_tokens']
    from .jobs import encode
    ctx.conn.execute("UPDATE translation_jobs SET state='running',provider=?,model=?,options=? WHERE id=?",
                     (provider.info.name, model, encode(options), job_id))
    ctx.conn.commit()
    if hasattr(provider, 'cancellation'):
        provider.cancellation = cancellation
    completed = {r['key'] for r in ctx.conn.execute('SELECT * FROM job_results WHERE job_id=?', (job_id,))
                 if r['target_text'] or r['applied']}
    registered = {r['key']: r for r in ctx.conn.execute('SELECT * FROM job_results WHERE job_id=?', (job_id,))}
    if allow_service_memory is None:
        allow_service_memory = provider.info.wave != 2

    def save(key: str, target_text: str, origin: str, *, kind=None, method='direct', saved_model=''):
        stage_result(ctx.conn, job_id, key, target_text, origin, kind=kind,
                     model=saved_model, method=method)

    pending: list[dict] = []
    sources = ctx.source_values
    reasons = {}

    def record_errors():
        ctx.conn.executemany("UPDATE job_results SET error=? WHERE job_id=? AND key=? "
                             "AND target_text IS NULL AND applied=0",
                             [(message,job_id,key) for key,message in reasons.items()])
        reasons.clear()

    for row in rows:
        key, text = row["key"], row["source"]
        if cancellation.cancelled:
            break
        if key in completed:
            continue
        current_unit = ctx.conn.execute('SELECT * FROM translation_units WHERE project_id=? AND key=?',
                                        (ctx.project_id, key)).fetchone()
        if (key not in registered or registered[key]['source_text'] != text
                or sources.get(key) != text
                or registered[key]['baseline'] != unit_value(current_unit)):
            reasons[key] = 'Исходник или перевод изменился'
            stats.failed.append((key, 'Source changed; export or plan this key again'))
            continue
        # Подстановка, равная текущему переводу строки, ничего не меняет (например, тот же
        # машинный перевод из памяти при его замене) — такая строка уходит переводчику.
        current_text = current_unit['target_text'] if current_unit else ''
        hit = vanilla_hit(vl, text) if use_vanilla and not retranslate else None
        if hit is not None and hit == current_text:
            hit = None
        if hit is not None:
            try:
                save(key, hit, 'vanilla')
                stats.from_vanilla += 1
                continue
            except ValueError:
                pass
        tm_hit = (tm_lookup_variant(ctx.conn, source_lang, target_lang, text,
                                   project_id=ctx.project_id, key=key,
                                   allow_unreviewed_service=allow_service_memory)
                  if use_memory and not retranslate else None)
        if tm_hit is not None and tm_hit['target_text'] == current_text:
            tm_hit = None
        if tm_hit is not None:
            try:
                save(key, tm_hit['target_text'], tm_hit['provider'], kind=tm_hit['origin_kind'],
                     method='memory', saved_model=tm_hit['model'])
                stats.from_memory += 1
                continue
            except ValueError:
                pass
        pending.append(row)
    record_errors()
    ctx.conn.commit()

    done = stats.from_vanilla + stats.from_memory + len(completed)
    from threading import Lock
    requests = 0
    counter_lock = Lock()

    def notify():
        if metrics_cb:
            metrics_cb(requests, stats.translated + len(completed), len(stats.failed))
        if progress_cb:
            progress_cb(done, stats.total)

    notify()

    batch_size = min(rows_per_request or getattr(provider, 'batch_size', 40), getattr(provider, 'batch_size', 40))
    if options.get('adaptive'):
        from . import adaptive
        batches = list(adaptive.batches(pending, rows_per_request or batch_size, lambda r:r['source'],
                                        options, adaptive.estimate(guidance)))
    elif options.get('web_pack'):
        from ck3loc.providers import web_pack
        batches = list(web_pack.batches(pending,batch_size,lambda row:row['source'],provider=provider.info.name))
    else:
        batches = [pending[i:i + batch_size] for i in range(0, len(pending), batch_size)]

    cooldown = getattr(provider,'cooldown',None) if options.get('adaptive') else None

    def send(batch, protected, terms, attempt=0):
        """Один запрос к переводчику; в него уходят только строки, которые есть что переводить.

        Пустые строки и строки из одних кодов возвращаются как есть: модели
        выбрасывают их из ответа, из-за чего перестаёт совпадать число строк.
        """
        positions = [i for i, p in enumerate(protected) if not nothing_to_translate(p.text)]
        if not positions:
            return [p.text for p in protected]
        nonlocal requests
        if cooldown is not None:
            cooldown.wait(attempt)
        with counter_lock:
            if before_request is not None:
                before_request()
            requests += 1
        try:
            results = provider.translate_batch(
                [protected[i].text for i in positions], source_lang, target_lang,
                glossary=terms, context_types=[key_type(batch[i]["key"]) for i in positions],
                **({'guidance': guidance} if guidance else {}),
            )
        except ProviderThrottled as exc:
            if cooldown is None or not exc.retry_after:
                raise
            cooldown.defer(exc.retry_after,attempt)
            if attempt>=2:
                raise
            return send(batch,protected,terms,attempt+1)
        if len(results) != len(positions) or any(not isinstance(t, str) for t in results):
            raise ProviderIncomplete('Incomplete batch: translation count does not match request')
        merged = [p.text for p in protected]
        for i, translated in zip(positions, results):
            merged[i] = translated
        return merged

    def request(item):
        """Один запрос в рабочем потоке; базу не трогает.

        Если провайдер вернул не столько строк, батч дробится надвое и
        повторяется — одна сломанная строка не должна уносить весь батч и
        останавливать задание. Возвращает куски
        (строки, защищённые, переводы или None, ошибка или None).
        """
        batch, protected, terms = item
        if cancellation.cancelled:
            return []
        try:
            results = send(batch, protected, terms)
            if options.get('adaptive') and len(batch)>1 and not cancellation.cancelled:
                invalid = []
                for i,(row,prot,value) in enumerate(zip(batch,protected,results)):
                    restored, problems = restore(value,prot.mapping)
                    if problems or validate_translation(row['source'],restored):
                        invalid.append(i)
                if invalid and len(invalid)<len(batch):
                    good = sorted(set(range(len(batch)))-set(invalid))
                    valid = [([batch[i] for i in good], [protected[i] for i in good],
                              [results[i] for i in good], None)]
                    try:
                        repaired = send([batch[i] for i in invalid], [protected[i] for i in invalid], terms)
                    except Exception as error:
                        return valid + [([batch[i] for i in invalid], [protected[i] for i in invalid], None,error)]
                    for i,value in zip(invalid,repaired):
                        results[i] = value
            return [(batch, protected, results, None)]
        except ProviderIncomplete as exc:
            if len(batch) <= 1:
                return [(batch, protected, None, exc)]
            middle = len(batch) // 2
            first = request((batch[:middle], protected[:middle], terms))
            if any(isinstance(chunk[3],ProviderPaused) for chunk in first):
                return first
            return first + request((batch[middle:], protected[middle:], terms))
        except Exception as exc:  # noqa: BLE001 — ошибка провайдера не роняет очередь
            return [(batch, protected, None, exc)]

    def save_batch(batch, protected, results):
        for r, prot, translated in zip(batch, protected, results):
            reasons[r['key']] = 'Перевод не прошёл проверку текста или игровых кодов'
            target, problems = restore(translated, prot.mapping)
            if problems:
                stats.failed.append((r["key"], "; ".join(problems)))
                continue
            errors = validate_translation(r["source"], target)
            if errors:
                stats.failed.append((r["key"], "; ".join(errors)))
                continue
            try:
                save(r["key"], target, provider.info.name, saved_model=model)
            except ValueError as exc:
                stats.failed.append((r['key'], str(exc)))
                continue
            reasons.pop(r['key'], None)
            if live_rows:
                wave_results[r['key']] = target
            stats.from_api += 1

    def prepare(batch):
        budget = 6000
        if options.get('adaptive') and glossary:
            context, _ = adaptive.capacity(options, adaptive.estimate(guidance))
            budget = min(budget,max(0,context-sum(sum(adaptive.costs(r['source'])) for r in batch)))
        return (batch, [protect(r['source']) for r in batch],
                relevant_glossary(glossary, [r['source'] for r in batch], max_chars=budget))

    recent = []
    paused = False

    def display(wave):
        nonlocal recent
        if not live_rows:
            return []
        active = [dict(key=r['key'], source=r['source'], status='Переводится', selectable=False)
                  for batch, _, _ in wave for r in batch[:12]][:12]
        live_rows(active + recent[:12])
        return active

    def outcomes_by_completion():
        from concurrent.futures import FIRST_COMPLETED, wait

        if options.get('adaptive') and not request_pause and workers > 1:
            # Keep the application DB on this thread. Drain in-flight drafts on pause/stop.
            with ThreadPoolExecutor(max_workers=workers) as pool:
                pending_requests = {}
                cursor = 0
                width = min(2, workers)
                while pending_requests or cursor < len(batches):
                    while (not paused and not cancellation.cancelled and cursor < len(batches)
                           and len(pending_requests) < width):
                        item = prepare(batches[cursor])
                        pending_requests[pool.submit(request,item)] = item
                        cursor += 1
                    if not pending_requests:
                        break
                    display(pending_requests.values())
                    ready, _ = wait(pending_requests, return_when=FIRST_COMPLETED)
                    wave = [pending_requests.pop(f) for f in ready]
                    results = [f.result() for f in ready]
                    if any(len(part)!=1 or part[0][3] is not None for part in results):
                        width = max(1, width//2)
                    else:
                        width = min(workers, width+1)
                    yield wave, results, display(wave)
            return
        for start in range(0,len(batches),workers):
            if paused or cancellation.cancelled:
                break
            if start and request_pause and wait_pause(request_pause,cancellation):
                break
            wave = [prepare(batch) for batch in batches[start:start+workers]]
            active = display(wave)
            if len(wave)==1:
                yield wave, [request(wave[0])], active
            else:
                with ThreadPoolExecutor(max_workers=len(wave)) as pool:
                    yield wave, list(pool.map(request,wave)), active

    for wave, outcomes, active in outcomes_by_completion():
        wave_results = {}
        for (batch, _protected, _terms), chunks in zip(wave, outcomes):
            for sub_batch, sub_protected, results, error in chunks:
                if error is None:
                    save_batch(sub_batch, sub_protected, results)
                elif isinstance(error, ProviderPaused):
                    reasons.update((r['key'],'Сервис приостановил запросы') for r in sub_batch)
                    stats.state = 'paused'
                    stats.failed.append((sub_batch[0]['key'], str(error)))
                    paused = True
                else:
                    reasons.update((r['key'],'Неполный ответ' if isinstance(error,ProviderIncomplete)
                                    else 'Ошибка запроса к сервису') for r in sub_batch)
                    stats.failed.extend((r["key"], str(error)) for r in sub_batch)
            # Строки разобранного батча считаем всегда, даже если он упал:
            # иначе полоса прогресса замирает на нуле при первой же ошибке.
            done += len(batch)
            notify()
        record_errors()
        ctx.conn.commit()
        if live_rows:
            recent = []
            for item in active:
                target = wave_results.get(item['key'], '')
                recent.append(dict(item, after=target or '', status='Готово' if target else 'Не переведено'))
            live_rows(recent)
    if cancellation.cancelled:
        stats.state = 'stopped'
    elif stats.state == 'draft' and stats.failed:
        stats.state = 'failed'
    elif stats.state == 'draft':
        stats.state = 'completed'
    ctx.conn.execute('UPDATE translation_jobs SET state=? WHERE id=?', (stats.state, job_id))
    ctx.conn.commit()
    return stats


def plan_translation(ctx, rows, provider_name: str, *, retranslate=False, use_vanilla=True,
                     use_memory=True, allow_service_memory=False, vanilla_lookup=None,
                     rows_per_request=40, workers=1, request_pause=0.0) -> list[dict]:
    """Pure preview: no requests, jobs, unit changes or memory usage timestamps."""
    from .provenance import LLM_PROVIDERS
    vl = vanilla_lookup if vanilla_lookup is not None else build_vanilla_lookup(
        ctx.project['source_lang'], ctx.project['target_lang']) if use_vanilla and not retranslate else {}
    result = []
    for row in rows:
        current = row.get('current_target') or ''
        hit = vanilla_hit(vl, row['source']) if use_vanilla and not retranslate else None
        if hit is not None and hit == current:
            hit = None
        memory = tm_lookup_variant(ctx.conn, ctx.project['source_lang'], ctx.project['target_lang'],
            row['source'], project_id=ctx.project_id, key=row['key'],
            allow_unreviewed_service=allow_service_memory or provider_name not in LLM_PROVIDERS
            ) if use_memory and not retranslate and hit is None else None
        if memory is not None and memory['target_text'] == current:
            memory = None
        result.append({**row, 'reuse': 'vanilla' if hit else 'memory' if memory else '',
                       'reuse_target': hit or (memory['target_text'] if memory else ''),
                       'reuse_provider': memory['provider'] if memory else 'vanilla' if hit else provider_name})
    return result
