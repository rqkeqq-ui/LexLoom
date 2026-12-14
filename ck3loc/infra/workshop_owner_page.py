"""Parse the English owner view after identity checks in workshop_delete.parse_page."""
from __future__ import annotations

import hashlib
from html.parser import HTMLParser
import json
import re
from urllib.parse import parse_qs, urlsplit


_LABELS = {'Unique Visitors': 'unique_visitors', 'Current Subscribers': 'subscriptions',
           'Current Favorites': 'favorited'}
_CHECK = re.compile(r'visibilityselect_option_([0-3])_check')
_CHILD = re.compile(r'https://steamcommunity\.com/(?:workshop|sharedfiles)/filedetails/\?id=([1-9][0-9]{0,19})')


def _require(ok) -> None:
    if not ok:
        raise ValueError('Incomplete or ambiguous Steam Workshop owner page')


class _Owner(HTMLParser):
    def __init__(self, proof: dict):
        super().__init__()
        self.proof = proof
        self.stack = []
        self.seen = set()
        self.checks = {}
        self.tags = []
        self.children = []
        self.description = []
        self.dates = []
        self.counters = {}
        self.in_stats = False
        self.cells = []
        self.in_cell = False
        self.sub = False

    def _link(self, href: str) -> None:
        if 'RequiredItems' in self.stack:
            match = _CHILD.fullmatch(href)
            _require(match and int(match[1]) < 2**64 and match[1] != self.proof['item'])
            if match[1] not in self.children:
                self.children.append(match[1])
        elif 'rightDetailsBlock' in self.stack and 'requiredtags' in href.lower():
            # Steam uses raw '&section=' which HTMLParser decodes as '&sect' + 'ion='.
            url = urlsplit(href.replace('§ion=readytouseitems', '&section=readytouseitems'))
            query = parse_qs(url.query, keep_blank_values=True, errors='strict')
            tags = query.get('requiredtags[]', [])
            _require(url.scheme == 'https' and url.netloc == 'steamcommunity.com'
                     and url.path.rstrip('/') == '/workshop/browse'
                     and query.get('appid') == [self.proof['app']]
                     and query.get('section') == ['readytouseitems'] and len(tags) == 1
                     and 0 < len(tags[0]) < 100 and tags[0].isprintable())
            if tags[0] not in self.tags:
                self.tags.append(tags[0])

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        ident = values.get('id') or ''
        classes = (values.get('class') or '').split()
        if 'workshopItemDescription' in self.stack:
            if tag == 'div':
                self.stack.append('')
            self.description.append((tag, values.get('href'), values.get('src')))
            return
        if tag == 'div':
            role = next((name for name in ('workshopItemDescription', 'rightDetailsBlock',
                                          'detailsStatLeft', 'detailsStatRight') if name in classes), '')
            if ident == 'RequiredItems':
                role = ident
            if role in ('RequiredItems', 'workshopItemDescription'):
                _require(role not in self.seen)
            self.stack.append(role)
            self.seen.add(role)
        elif tag == 'img' and (check := _CHECK.fullmatch(ident)):
            styles = re.findall(r'(?:^|;)\s*visibility\s*:\s*(visible|hidden)\s*(?=;|$)',
                                values.get('style') or '', re.I)
            _require(check[1] not in self.checks and len(styles) == 1)
            self.checks[check[1]] = styles[0].lower() == 'visible'
        elif tag == 'a':
            self._link(values.get('href') or '')
        elif tag == 'table' and 'stats_table' in classes:
            _require('stats_table' not in self.seen)
            self.seen.add('stats_table')
            self.in_stats = True
        elif self.in_stats:
            if tag == 'tr':
                self.cells = []
            elif tag == 'td':
                self.in_cell = True
                self.cells.append('')
            elif tag == 'span' and 'sub' in classes:
                self.sub = True

    def handle_endtag(self, tag):
        if tag == 'div' and self.stack:
            self.stack.pop()
        elif self.in_stats:
            if tag == 'table':
                self.in_stats = False
            elif tag == 'td':
                self.in_cell = False
            elif tag == 'span':
                self.sub = False
            elif tag == 'tr' and len(self.cells) == 2:
                number, label = (cell.strip() for cell in self.cells)
                key = _LABELS.get(label)
                if key:
                    _require(key not in self.counters)
                    valid = re.fullmatch(r'(?:[0-9]{1,20}|[0-9]{1,3}(?:,[0-9]{3}){1,6})', number)
                    self.counters[key] = int(number.replace(',', '')) if valid else None

    def handle_data(self, data):
        if 'workshopItemDescription' in self.stack:
            self.description.append(data)
        elif self.in_stats and self.in_cell and not self.sub:
            self.cells[-1] += data
        elif self.stack and self.stack[-1] in ('detailsStatLeft', 'detailsStatRight') and data.strip():
            self.dates.append(data.strip())


def parse(text: str, proof: dict) -> dict:
    """Use only the displayed date for revision checks. Steam omits timezone and year."""
    page = _Owner(proof)
    page.feed(text)
    page.close()
    _require(len(page.checks) == 4 and sum(page.checks.values()) == 1)
    _require({'rightDetailsBlock', 'workshopItemDescription', 'detailsStatRight'} <= page.seen
             and not any(page.stack) and not page.in_stats and page.dates)
    _require('RequiredItems' not in page.seen or page.children)
    visible = next(int(code) for code, enabled in page.checks.items() if enabled)
    content = json.dumps([proof, page.dates, page.description], sort_keys=True).encode()
    stats = dict.fromkeys(('views', 'unique_visitors', 'subscriptions', 'favorited', 'lifetime_subscriptions'))
    stats.update(page.counters)
    return dict(visibility=visible, tags=page.tags, children=page.children, statistics=stats,
                updated=None, created=None, content_revision=hashlib.sha256(content).hexdigest())
