"""Получает токен VK для поиска музыки и сам вписывает его в .env. Запусти: python get_vk_token.py"""

import re
import shutil
from getpass import getpass
from pathlib import Path

from vkpymusic import KateMobileClient, TokenReceiver

ENV = Path(__file__).with_name(".env")


def save_token(token: str) -> None:
    if not ENV.exists():
        shutil.copy(ENV.with_name(".env.example"), ENV)
    text = ENV.read_text(encoding="utf-8")
    line = f"VK_TOKEN={token}"
    if re.search(r"^VK_TOKEN=.*$", text, flags=re.M):
        text = re.sub(r"^VK_TOKEN=.*$", lambda _: line, text, flags=re.M)
    else:
        text = text.rstrip("\n") + f"\n{line}\n"
    ENV.write_text(text, encoding="utf-8")


login = input("Логин VK (телефон или почта): ").strip()
password = getpass("Пароль (не отображается при вводе): ")

receiver = TokenReceiver(login, password, client=KateMobileClient)
if receiver.auth():
    save_token(receiver.get_token())
    print("\n✅ Готово! Токен записан в .env, перезапусти бота")
else:
    print("\n❌ Не получилось войти. Проверь логин и пароль")
