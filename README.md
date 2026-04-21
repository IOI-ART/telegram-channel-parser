# Парсер Telegram-каналов

CLI-утилита на Python + Telethon. Выгружает посты публичных и приватных каналов в структуру

```
data/<slug_канала>/YYYY-MM-DD/<id>.json
data/<slug_канала>/YYYY-MM-DD/media/<id>_<type>_<i>.<ext>
```

Помнит прогресс в `config/state.json` и при повторном запуске `sync` докачивает только новое.

## Установка

1. Создайте venv и поставьте зависимости:

   ```bash
   python -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

2. Авторизуйтесь — один из двух путей ниже.

## Авторизация

### Вариант A — классический (`init` + свой api_id)

1. Получите API-ключи: https://my.telegram.org → *API development tools* → `api_id` и `api_hash`.
2. Скопируйте `.env.example` → `.env`, заполните `API_ID`, `API_HASH`, опционально `PHONE`.
3. Запустите:

   ```bash
   python -m tg_parser init
   ```

   Telegram пришлёт код — введите в терминал. Если включён 2FA, утилита спросит пароль. После успеха в `session/parser.session` лежит сессия — больше авторизация не потребуется.

### Вариант B — импорт сессии из Telegram Desktop (`import-tdata`)

Подходит, если:
- my.telegram.org не открывается из вашего региона / VPN режет доступ к API development tools;
- на номер наложен `FLOOD_WAIT` по `send_code_request` после неудачных попыток входа;
- не хочется возиться с получением собственного `api_id`.

Требование: у вас установлен и **уже залогинен** Telegram Desktop (папка `tdata` существует и не пуста).

Для старых версий `tdata` используется текущий импорт через `opentele`. Если `opentele` натыкается на современный формат Telegram Desktop и падает на ошибках чтения `tdata`, команда автоматически переключается на fallback через `mtcute`.

```bash
pip install -r requirements-import.txt          # Python-зависимости для import-tdata
npm install                                     # локальный helper для fallback через mtcute
python -m tg_parser import-tdata                 # путь к tdata определится по ОС
# или с явным путём:
python -m tg_parser import-tdata --tdata "/path/to/tdata"
# если в TDesktop включён Local Passcode:
python -m tg_parser import-tdata --passcode
```

Команда читает `tdata`, создаёт `session/parser.session` и дописывает в `.env` публичные `API_ID`/`API_HASH` официального Telegram Desktop — это не пользовательские секреты, а opensource-значения, привязанные к импортированной сессии. Если основной путь через `opentele` совместим с вашим `tdata`, будет использован он; если нет, fallback через `mtcute` конвертирует `tdata` в Telethon string session и сохранит её в тот же `session/parser.session`. Дальше всё работает как обычно (`pick`, `add`, `sync`).

Стандартные пути к tdata:
| ОС | Путь |
|----|------|
| macOS | `~/Library/Application Support/Telegram Desktop/tdata` |
| Linux | `~/.local/share/TelegramDesktop/tdata` |
| Windows | `%APPDATA%/Telegram Desktop/tdata` |

Важно: после `import-tdata` **не открывайте тот же Telegram Desktop, пока работает `sync`** — две сессии с одного api_id могут привести к разлогину одной из них. Либо закройте TDesktop, либо скопируйте `tdata` в отдельное место и укажите его через `--tdata`.

`--passcode` нужен только если в Telegram Desktop включён `Local Passcode`. В этом режиме команда запросит passcode один раз и передаст его как в `opentele`, так и в fallback helper. При неверном passcode импорт завершится явной ошибкой.

## Список каналов

Сначала создайте локальный рабочий файл:

```bash
cp channels.example.txt channels.txt
```

`channels.txt` добавлен в `.gitignore`, поэтому ваши каналы не попадут в публичный репозиторий. В `channels.example.txt` лежат безопасные демо-значения, которые можно заменить своими.

После этого есть два способа наполнить `channels.txt`:

### Вручную

```bash
python -m tg_parser add @durov https://t.me/telegram -1001234567890
```

Или открыть `channels.txt` в редакторе — формат описан в комментариях в `channels.example.txt`.

### Интерактивно из своих подписок

```bash
python -m tg_parser pick
```

Утилита покажет пронумерованный список каналов из ваших диалогов. Введите номера через запятую (`1,3,5`) или `all`.

## Выгрузка постов

```bash
# только новые посты (дефолт), только фото
python -m tg_parser sync

# всё с указанной даты, фото + видео
python -m tg_parser sync --since 2025-01-01 --media photo,video

# диапазон дат, без медиа
python -m tg_parser sync --from 2024-06-01 --to 2024-06-30 --no-media

# вся история одного канала, все типы медиа
python -m tg_parser sync --channel @durov --all --media photo,video,document,voice,round,sticker

# ничего не писать, посмотреть план
python -m tg_parser sync --since 2026-04-01 --dry-run
```

### Флаги глубины

| Флаг | Эффект |
|------|--------|
| *(без флагов)* | Только посты с `id > last_message_id`. Дефолт, быстрый. |
| `--since YYYY-MM-DD` | Всё начиная с даты (включительно). |
| `--from YYYY-MM-DD --to YYYY-MM-DD` | Диапазон дат, обе границы включительны. |
| `--all` | Вся история канала с первого поста. Долго для крупных каналов. |

### Фильтрация медиа

`--media photo,video,document,voice,round,sticker` — типы через запятую. По умолчанию: `photo`. `--no-media` полностью отключает загрузку. Посты с пропущенным медиа всё равно сохраняются, но `media[i].path = null` и `reason = "skipped_by_filter"` — потом можно докачать, поменяв фильтр и запустив `sync --force`.

### Список статусов

```bash
python -m tg_parser list
```

Покажет, что есть в `channels.txt` и состояние из `state.json`: `last_message_id`, сколько всего сохранено, когда был последний sync.

## TUI-режим

Если не хочется каждый раз вспоминать флаги, есть интерактивный дашборд:

```bash
pip install -r requirements-ui.txt
python -m tg_parser ui
```

В одном экране — список каналов (слева), детали выделенного (справа), живой лог снизу. Горячие клавиши:

| Клавиша | Действие |
|---------|----------|
| `p` | Выбор каналов из своих подписок (PickScreen) |
| `s` | Форма параметров sync (режим, даты, медиа, dry-run) |
| `r` | Перечитать state.json |
| `q` | Выход |
| `Ctrl+C` | Отмена текущего sync (state сохраняется) |

TUI не обязателен — все неинтерактивные команды (`init`, `sync`, `pick`, `add`, `list`, `import-tdata`) продолжают работать из скриптов и cron как раньше. `requirements-ui.txt` не нужен, если вы не пользуетесь `ui`.

## Структура сохранённого поста

```json
{
  "id": 12345,
  "channel": "@channelname",
  "channel_title": "Название канала",
  "date": "2026-04-21T14:22:10+00:00",
  "text": "Текст поста",
  "views": 15200,
  "forwards": 42,
  "reactions": [{"emoji": "👍", "count": 88, "custom_emoji_id": null}],
  "reply_to_msg_id": null,
  "grouped_id": null,
  "edited_at": null,
  "scraped_at": "2026-04-21T15:30:12Z",
  "media": [
    {"type": "photo", "path": "media/12345_photo.jpg", "size": 482103}
  ]
}
```

## FloodWait и возобновление

Telethon может получить `FloodWaitError` при быстрой выгрузке истории. Парсер автоматически ждёт указанное число секунд и продолжает с того же места. Состояние сохраняется каждые 25 постов, так что прерывание по `Ctrl+C` не потребует полного рестарта — повторный `sync` подхватит `last_message_id`.
