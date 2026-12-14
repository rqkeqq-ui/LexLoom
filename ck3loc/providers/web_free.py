"""Бесплатные веб-переводчики через библиотеку translators (UlionTse, GPL-3.0).

Библиотека обращается к веб-версиям сервисов без ключа API. Это неофициальные
пути: сервис может ограничить частые запросы или изменить сайт. Поэтому
запросы стартуют с паузой, по умолчанию последовательно, а любая ошибка
сервиса ставит задание на паузу — готовые строки сохраняются.

Набор движков отобран живой проверкой EN→RU с игровыми кодами CK3:
остальные движки библиотеки ломают маркеры ⟦Tn⟧ или не поддерживают русский.
"""

from __future__ import annotations

import os
import threading
import time

from ck3loc.core import net
from . import web_pack

from .base import ProviderIncomplete, ProviderError, ProviderInfo, ProviderPaused, TranslationProvider, lang_code
from .google_free import _NOTHING_TO_TRANSLATE, normalize_marks, split_edges

_IMPORT_LOCK = threading.Lock()


def _library():
    """Загрузить translators по требованию (импорт ~2 с) без определения региона по сети.

    Без translators_default_region библиотека при первом запросе отправляет
    IP-адрес сторонним сервисам геолокации, чтобы выбрать сервер.
    """
    with _IMPORT_LOCK:
        os.environ.setdefault('translators_default_region', 'EN')
        import translators
        return translators


def _new_server():
    _library()  # Set the region before loading the module.
    from translators.server import TranslatorsServer
    return TranslatorsServer()


class WebFreeProvider(TranslationProvider):
    engine = ''
    url = ''           # адрес сервиса — для выбора системного прокси
    # Объединение коротких строк включается на одно задание.
    batch_size = 1
    delay = 0.5        # пауза между запросами — и между пачками
    max_workers = 1
    packed_workers = 2
    cancellation = None
    cooldown = None

    def __init__(self, api_key: str = "", **options):
        super().__init__(api_key, **options)
        if options.get('web_pack'):
            self.batch_size = web_pack.MAX_ROWS
            if options.get('web_workers',1)>1:
                self.max_workers = self.packed_workers
        self._gate = threading.Lock()
        self._paused = threading.Event()
        self._clients = []
        self._last_request: float | None = None

    def _wait_turn(self) -> None:
        now = time.monotonic()
        if self._last_request is not None and (wait := self.delay - (now - self._last_request)) > 0:
            time.sleep(wait)

    def translate_batch(self, texts, source_lang, target_lang,
                        glossary=None, context_types=None):
        if self.options.get('web_pack') and len(texts)>1:
            return web_pack.translate(texts,lambda data:self.translate_batch([data],source_lang,target_lang)[0], provider=self.info.name)
        if any(len(s.strip()) > web_pack.CHAR_LIMITS.get(self.info.name, float('inf')) for s in texts):
            raise ProviderIncomplete(f'{self.engine}: строка длиннее {web_pack.CHAR_LIMITS[self.info.name]} символов')
        source, target = lang_code(source_lang), lang_code(target_lang)
        result = []
        for text in texts:
            if not text.strip() or _NOTHING_TO_TRANSLATE.fullmatch(text):
                result.append(text)
                continue
            if self.max_workers==1:
                self._wait_turn()
            head, core, tail = split_edges(text)
            try:
                result.append(head + self._translate(core, source, target) + tail)
            finally:
                if self.max_workers==1:
                    self._last_request = time.monotonic()
        return result

    def _translate(self, text: str, source: str, target: str) -> str:
        title = self.info.title.split(' · ')[0]
        try:
            if self.max_workers==1:
                ts = _library()
            else:
                with self._gate:
                    if self._paused.is_set():
                        raise ProviderPaused('Задание приостановлено')
                    ts = self._clients.pop() if self._clients else _new_server()
                    self._wait_turn()
                    if self._paused.is_set() or (self.cancellation and self.cancellation.cancelled):
                        raise ProviderPaused('Задание приостановлено')
                    self._last_request = time.monotonic()
        except ImportError as exc:
            raise ProviderError(f'{title}: не установлена библиотека translators ({exc})') from exc
        proxy = net.proxy_for(self.url)
        try:
            for attempt in range(4):
                if self.cooldown:
                    self.cooldown.wait(attempt)
                try:
                    answer = ts.translate_text(text, translator=self.engine, from_language=source, to_language=target,
                                               proxies={'http': proxy, 'https': proxy} if proxy else {},
                                               http_client='requests', timeout=30)
                    break
                except Exception as exc:
                    response = getattr(exc,'response',None)
                    if not self.cooldown or getattr(response,'status_code',0) not in (429,502,503,504):
                        raise
                    self.cooldown.defer(response.headers.get('Retry-After'),attempt)
                    if attempt==3:
                        raise ProviderPaused('Лимит запросов. Продолжите позже.') from exc
            if not isinstance(answer,str):
                raise ValueError('Неожиданный ответ')
        except ProviderPaused:
            self._paused.set()
            raise
        except Exception as exc:  # noqa: BLE001 — сервис ограничил запросы, изменил сайт или недоступен
            self._paused.set()
            raise ProviderPaused(f'{title} (бесплатно) не ответил: {type(exc).__name__}. '
                                 'Готовые строки сохранены, продолжите позже или выберите другой переводчик') from exc
        if self.max_workers>1:
            with self._gate:
                self._clients.append(ts)
        return normalize_marks(answer)


def _provider(name: str, title: str, engine: str, url: str) -> type[WebFreeProvider]:
    return type(f'{engine.title()}FreeProvider', (WebFreeProvider,), {
        'info': ProviderInfo(name, title, needs_key=False, wave=1), 'engine': engine, 'url': url,
        '__doc__': f'{title} через translators.'})


BingFreeProvider = _provider('bing_free', 'Bing Translator · бесплатно', 'bing', 'https://www.bing.com/translator')
GoogleWebFreeProvider = _provider('google_web_free', 'Google (веб-версия) · бесплатно', 'google',
                                  'https://translate.google.com')
YandexFreeProvider = _provider('yandex_free', 'Яндекс Переводчик · бесплатно', 'yandex', 'https://translate.yandex.com')
AlibabaFreeProvider = _provider('alibaba_free', 'Alibaba · бесплатно', 'alibaba', 'https://translate.alibaba.com')
WEB_FREE_PROVIDERS = (BingFreeProvider, GoogleWebFreeProvider, YandexFreeProvider, AlibabaFreeProvider)
