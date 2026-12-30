# iCloud Notes MCP

Read-only MCP для заметок iCloud. Сервер ходит в тот же CloudKit API, что и [icloud.com/notes](https://www.icloud.com/notes). На Linux этого достаточно: приложение Notes не нужно.

Запись, удаление и расшифровка заметок с паролем не поддерживаются.

Вложения скачиваются в `~/.config/icloud-notes-mcp/attachments/`. PDF всегда рендерится в PNG через `pdftoppm`. Если текстовый слой читаемый, MCP дополнительно отдаёт текст из `pdftotext`.

## Установка

```bash
cd /home/deck/Projects/icloud-notes-mcp
python3 -m venv .venv
.venv/bin/pip install -e .
```

## Вход в iCloud

Если сессии нет, MCP сам откроет Chrome при первом запросе. Войди ключом доступа, как на icloud.com. Сессия кладётся в `~/.config/icloud-notes-mcp/`. Пароль в `mcp.json` не пишется.

Ручной вход в терминале тоже работает:

```bash
.venv/bin/icloud-notes-mcp login
```

Парольный вход оставлен только как запасной вариант: `login --password`.

Проверка:

```bash
.venv/bin/icloud-notes-mcp status
```

Если включена Advanced Data Protection и веб-доступ к iCloud выключен, CloudKit Notes с этой машины не откроется.

## MCP

Сервер уже прописан в `.cursor/mcp.json`. Инструменты:

- `icloud_notes_auth_status`
- `icloud_notes_list_folders`
- `icloud_notes_list`
- `icloud_notes_search`
- `icloud_notes_get`
- `icloud_notes_get_attachment`

Это неофициальный API Apple. Он может сломаться без предупреждения.
