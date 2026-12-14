"""Account-scoped Workshop operations. Mutations require positive state checks."""
from __future__ import annotations

import re
from typing import Protocol


def queue(ids: list[str]) -> list[str]:
    if not ids or any(not isinstance(key, str) or not re.fullmatch('[1-9][0-9]{0,19}', key)
                      or int(key) >= 2**64 for key in ids):
        raise ValueError('Проверьте ID Workshop')
    return list(dict.fromkeys(ids))


class Subscriber(Protocol):
    owner: str

    def status(self, app: str, item: str) -> bool | None: ...
    def update(self, app: str, item: str, subscribe: bool) -> None: ...


def change(client: Subscriber, owner: str, app: str, item: str, subscribe: bool) -> str:
    queue([owner, app, item])

    def check():
        if not owner or client.owner != owner:
            raise ValueError('Сменился аккаунт Steam')

    check()
    before = client.status(app, item)
    check()
    if before is None:
        return 'unknown'
    if before is subscribe:
        return 'already' if subscribe else 'absent'
    try:
        client.update(app, item, subscribe)
    except OSError:
        pass  # The response may have been lost. Only a readback can settle it.
    check()
    after = client.status(app, item)
    check()
    if after is not subscribe:
        return 'unknown'
    return 'subscribed' if subscribe else 'unsubscribed'
