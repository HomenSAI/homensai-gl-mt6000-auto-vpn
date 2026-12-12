# news/ — project news and the update check

The router module HomenS.AI Auto VPN (from 2.1.0-alpha12-111 on) reads these files to show a news line in its web page and to tell the owner when a newer version exists. Nothing is installed automatically: the page only shows the news and opens an «Update» window; installing always needs the owner's own confirmation.

## How the router reads them
- Through the VPN only (never directly through the provider), once per 6 hours and when the page is opened, with ETag (an unchanged file is not downloaded again).
- No telemetry: the request carries no router id, version or MAC.
- Limits enforced by the reader: file ≤ 32 KB, ≤ 20 items, text ≤ 240 characters, plain text only (no HTML), links only to `github.com/HomenSAI/*` and `homensai.github.io/*`. Anything else is dropped.
- Users can switch the news and the update check off in the settings; by default only the `stable` channel is offered as an update.

## news.json (format version 1)
```
{"v": 1, "updated": "<UTC ISO time>", "items": [
  {"id": "<stable unique id>", "kind": "work|ready|important|info", "date": "<UTC ISO time>",
   "version": "<package version or empty>", "for": "<version range or empty = everyone>", "channel": "stable|alpha",
   "text": {"ru": "...", "en": "..."}, "link": "<allowed link>", "until": "<YYYY-MM-DD>"}]}
```
- `kind`: `work` = in progress (orange), `ready` = a version is ready (green, «Update» button), `important` = security or a required action (red), `info` = information (blue).
- `for`: `<X`, `>=X` or `X..Y` (package versions); empty = shown to everyone.
- `until`: the item is hidden after this date. `id` never changes (the page remembers «hidden» by id).

## latest.json (format version 1)
`channels.stable` / `channels.alpha`: `version`, `tag`, `date`, `link` (the GitHub release), `sha256` of the package, `sig` (the owner's signature of this file's package entry; `null` until the signing keys exist — then the page shows a risk warning and asks for an explicit confirmation).

## Who writes them
The release pipeline of the project (`news work`, `news ready`, `news important` steps) and the owner by hand. Every change is a normal commit in this folder.

---

# news/ — новости проекта и проверка обновлений (кратко по-русски)
Модуль на роутере (с версии 2.1.0-alpha12-111) читает эти файлы: показывает бегущую строку новостей и сообщает, что вышла новая версия. Ничего не ставится само — только окно «Обновление» и установка после подтверждения владельцем. Чтение только через VPN, раз в 6 ч, без телеметрии; ограничения размера, только текст, ссылки только на GitHub HomenSAI. Формат — выше.
