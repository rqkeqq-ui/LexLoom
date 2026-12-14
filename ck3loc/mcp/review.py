"""Human confirmation on the local console, separate from the stdio transport."""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys

from ck3loc.app import chat_changes
from ck3loc.app.library import Library
from ck3loc.core.profiles import PROFILES


def main() -> int:
    parser = argparse.ArgumentParser(description='Проверить один запрос LexLoom')
    parser.add_argument('--game',required=True,choices=tuple(PROFILES))
    parser.add_argument('request_id')
    args = parser.parse_args()
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        parser.error('Для подтверждения нужен интерактивный терминал')
    library = Library.installed(args.game)
    try:
        review = chat_changes.review(library,args.request_id)
        print(json.dumps(review,indent=2,ensure_ascii=False))
        print('Сверьте игру, мод и действие. Apply и Undo меняют проект. Write меняет файлы игры.')
        answer = input('Введите ID запроса для подтверждения. Другой ответ отменяет запрос.\n')
        result = chat_changes.decide(library,args.request_id,answer==args.request_id)
        print(json.dumps(result,ensure_ascii=False))
    except (ValueError,RuntimeError,OSError,sqlite3.Error,EOFError):
        print('Не удалось завершить операцию. Проверьте change_status и данные проекта.',file=sys.stderr)
        return 1
    return 0


if __name__=='__main__':
    raise SystemExit(main())
