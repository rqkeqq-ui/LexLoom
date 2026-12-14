"""Opt-in bounded batches for plain text endpoints, with strict row boundaries."""
from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Iterator
from typing import TypeVar

from .base import ProviderIncomplete

AUTO_ROWS = 8
MAX_ROWS = 30
MAX_BYTES = 5600
MAX_CHARS = 2800
# translators.Bing checks the entire string including delimiters and protected codes.
CHAR_LIMITS = {'bing_free': 1000, 'google_web_free': 5000, 'alibaba_free': 5000, 'yandex_free': 10000}


def char_limit(provider: str) -> int:
    return min(MAX_CHARS, CHAR_LIMITS.get(provider, MAX_CHARS))


T = TypeVar('T')
_BOUNDARY = re.compile(r'\[\[9[12]\d{3}\]\]')
_TOKEN = re.compile(r'⟦T\d+⟧')


def batches(items: Iterable[T], limit: int, source: Callable[[T],str], *, provider: str = "") -> Iterator[list[T]]:
    from ck3loc.core.tokens import protect

    group = []
    volume = size = 0
    for item in items:
        text = source(item)
        # Same fixed-width identifiers as translate. Count the edges too
        # so splitting off a prefix or suffix can only reduce the payload.
        protected = _TOKEN.sub('⟦T0000⟧', protect(text).text)
        length = len(protected)+22
        encoded = len(protected.encode('utf-8'))+22
        single = length>char_limit(provider) or encoded>MAX_BYTES or len(text.splitlines())>1 or _BOUNDARY.search(text)
        if group and (single or len(group)>=min(MAX_ROWS,limit) or volume+length>char_limit(provider) or size+encoded>MAX_BYTES):
            yield group
            group = []
            volume = size = 0
        if single:
            yield [item]
        else:
            group.append(item)
            volume += length
            size += encoded
    if group:
        yield group


def translate(texts: list[str], send: Callable[[str],str], *, provider: str = "") -> list[str]:
    from .google_free import split_edges

    parts = [split_edges(text) for text in texts]
    if len(parts)>MAX_ROWS or any(not core.strip() or _BOUNDARY.search(core) for _,core,_ in parts):
        raise ProviderIncomplete('Не удалось разделить строки пакета')
    # Local marker numbers restart at 1 on each line. Send unique aliases
    # within this packet so moving a marker across rows cannot pass validation.
    aliases = {}
    def alias(match: re.Match) -> str:
        key = f'⟦T{len(aliases)+1:04d}⟧'
        aliases[key] = match[0]
        return key

    parts = [(head,_TOKEN.sub(alias,core),tail) for head,core,tail in parts]
    pairs = [(f'[[91{i:03d}]]',f'[[92{i:03d}]]') for i in range(len(parts))]
    data = '\n'.join(f'{left} {core} {right}' for (left,right),(_,core,_) in zip(pairs,parts))
    if len(data)>char_limit(provider) or len(data.encode('utf-8'))>MAX_BYTES:
        raise ProviderIncomplete('Слишком длинный пакет')
    lines = send(data).strip().splitlines()
    if len(lines)!=len(parts):
        raise ProviderIncomplete('Изменилось число строк')
    result = []
    for line,(left,right),(head,source,tail) in zip(lines,pairs,parts):
        line = line.strip()
        if not (line.startswith(left) and line.endswith(right)):
            raise ProviderIncomplete('Порядок строк не подтверждён')
        value = line[len(left):-len(right)].strip()
        if not value or _BOUNDARY.search(value):
            raise ProviderIncomplete('Неверные границы строки')
        if sorted(_TOKEN.findall(value))!=sorted(_TOKEN.findall(source)):
            raise ProviderIncomplete('Маркеры переместились между строками')
        result.append(head+_TOKEN.sub(lambda m: aliases[m[0]], value)+tail)
    return result
