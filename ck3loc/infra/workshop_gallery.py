"""Steam Community's authenticated additional preview form. Never follow redirects."""
from __future__ import annotations

from dataclasses import dataclass, field
import json
from html.parser import HTMLParser
import re
from urllib.parse import urljoin, urlsplit

import httpx

from .steam_community import Community, HOST


@dataclass(repr=False)
class Form:
    action: str
    fields: dict[str, str] = field(default_factory=dict)
    file: bool = False
    previews: list[dict] | None = None


class _Parser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.forms: list[Form] = []
        self.current: Form | None = None

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == 'form':
            self.current = None
            if (values.get('id') == 'PreviewFileUpload' and (values.get('method') or '').lower() == 'post'
                    and (values.get('enctype') or '').lower() == 'multipart/form-data'):
                self.current = Form(values.get('action') or '')
                self.forms.append(self.current)
        if tag == 'input' and self.current:
            name = values.get('name')
            kind = (values.get('type') or '').lower()
            if kind == 'file' and name == 'file':
                self.current.file = True
            if name and kind == 'hidden':
                if name in self.current.fields:
                    raise ValueError('Ambiguous Workshop form')
                self.current.fields[name] = values.get('value') or ''

    def handle_endtag(self, tag):
        if tag == 'form':
            self.current = None


def _url(item: str) -> str:
    return HOST + '/sharedfiles/managepreviews/?id=' + item


def prepare(client: Community, proof: dict) -> Form:
    item = proof['item']
    try:
        page = client.http.get(_url(item), headers={'Cache-Control': 'no-cache'}, follow_redirects=False)
        page.raise_for_status()
    except httpx.HTTPError:
        raise OSError('Workshop preview manager unavailable') from None
    parser = _Parser()
    parser.feed(page.text)
    if len(parser.forms) != 1 or client.owner != proof['owner']:
        raise PermissionError('Missing Workshop preview form')
    form = parser.forms[0]
    form.action = urljoin(_url(item), form.action)
    fields = form.fields
    users = re.findall(r"""\bg_steamID\s*=\s*["']?(\d+)["']?\s*;""", page.text)
    items = re.findall(r"""\bpublishedfileid\s*=\s*["']?(\d+)["']?\s*;""", page.text)
    ids = [fields[key] for key in ('id', 'publishedfileid') if key in fields] + items
    if (users != [client.owner] or set(ids) != {item} or not form.file
            or fields.get('sessionid') != client._csrf or 'cloudfilenameprefix' not in fields
            or form.action != 'https://depot-ingest.discovery.steamserver.net/ugcupload/32'
            or fields.get('appid') != '766' or not fields.get('token')
            or fields.get('redirect_uri', '').split('?')[0] != HOST + '/sharedfiles/fileuploaded/'):
        raise PermissionError('Workshop preview form mismatch')
    fields['cloudfilenameprefix'] = item + '_preview_'
    matches = list(re.finditer(r'\bgPreviewImages\s*=\s*', page.text))
    if len(matches) == 1:
        form.previews, _ = json.JSONDecoder().raw_decode(page.text, matches[0].end())
        if not isinstance(form.previews, list):
            raise ValueError('Invalid Workshop previews')
    return form


def submit(client: Community, proof: dict, form: Form, filename: str, data: bytes) -> None:
    if client.owner != proof['owner'] or client._csrf != form.fields['sessionid']:
        raise PermissionError('Session changed')
    # Send the authorised upload form only to Steam's depot. The owner's
    # Community cookies must never leave the Community origin.
    request = httpx.Request('POST', form.action, data=form.fields,
                            files={'file': (filename, data, 'image/jpeg')},
                            headers={'Referer': HOST + '/', 'Origin': HOST})
    result = client.http.send(request, follow_redirects=False)
    if result.status_code in (302, 303):
        target = urlsplit(result.headers.get('Location', ''))
        if (target.scheme, target.netloc, target.path) != ('https', 'steamcommunity.com', '/sharedfiles/fileuploaded/'):
            raise OSError('Unexpected Steam upload callback')
        result = client.http.get(target.geturl(), follow_redirects=False)
    result.raise_for_status()


def remove(client: Community, proof: dict, preview: str) -> None:
    if client.owner != proof['owner'] or preview not in proof['gallery']:
        raise PermissionError('Session or gallery changed')
    client.http.post(HOST + '/sharedfiles/removepreview',
                     data=dict(id=proof['item'], sessionid=client._csrf, previewid=preview, ajax='true'),
                     headers={'Referer': _url(proof['item'])}, follow_redirects=False).raise_for_status()
