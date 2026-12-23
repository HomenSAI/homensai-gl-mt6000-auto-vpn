# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, stage Б part 1: puts the module codes (py/ov_codes.ROWS, VPN-OWN-NNN = 005-015-NNN) into the product
error database (vendor/errors/errors.VPN.json: namespaces.VPN.areas.OWN, area_numbers.OWN = "015"), then relocks
errors.lock. Idempotent: an existing VPN-OWN record is replaced by the current row (the module table is the source).

Area 015 belongs to VPN-OWN (private/fix-a1270/EXT-CONTRACT.md: «015 = VPN-OWN (занято)»; VPN-EXT moved to 016). The
tool refuses to run when another area holds 015 or a module key is already an alias of another record.
Texts: title = the first clause of the decoding; cause = the decoding; action by class (info / temp / perm); uk/de = the
EN draft (tag translation-draft), like the other a12 domains. A code that becomes wrong is NOT deleted: its row stays with
«недействителен, заменён на X» (owner rule 22.11).
Run: python router/ownvpn/errdb_own.py   then   python router/errdb_build.py"""
import hashlib
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
VENDOR = ROOT / 'vendor' / 'errors'
sys.path.insert(0, str(HERE / '../files/usr/lib/homensai-ov/py'))
import ov_codes  # noqa: E402

AREA, NUMBER = 'OWN', '015'
AREA_TITLE = 'свой VPN-модуль: режим «Свой VPN» (туннели WireGuard/OpenVPN, защита от утечки, возврат к GL)'
LEVEL = {'info': 'info', 'temp': 'warn', 'perm': 'error'}
ACTION = {
    'info': ('Ничего делать не нужно, это обычное событие.',
             'Nothing to do, this is a normal event.'),
    'temp': ('Обычно ничего делать не нужно, модуль повторит сам. Если код повторяется долго, посмотрите серверы на странице «Серверы и линии».',
             'Usually nothing to do, the module tries again by itself. If the code repeats for long, look at the servers on the page «Servers and lines».'),
    'perm': ('Сделайте то, что сказано в описании: сам модуль этого не исправит. VPN всегда можно отдать GL кнопкой «Вернуть управление GL».',
             'Do what the description says: the module cannot fix this by itself. You can always hand VPN to GL with «Give control back to GL».')}
TITLE_MAX = 90
# a94 B10 (A-15): the short title of a code whose generated title would be cut with «…» or would hold journal words (a complete plain
# sentence <= TITLE_MAX; None = the generated one stays). Keyed by the numeric tail of VPN-OWN-NNN. record() uses it.
TITLE_OVERRIDE = {}  # a13-149 texts: every decoding now begins with a plain sentence of its own, no title needs an override
# a12-111 errdb audit (owner rule 22.11.2026: a code that became wrong is never deleted, it is marked «недействителен, заменён на X» with
# the reason and the link): {code: (replacement, reason RU, reason EN)} -> the record gets status 'superseded', superseded_by and
# superseded_reason, superseded_since (package format; errdb_build writes the 's' row of errdb.txt; the public ERROR-DATABASE schema has no
# status - there the record gets deprecated + replaced_by, codes/VPN/OWN.json). The row of
# ov_codes keeps its text «Недействителен, заменён на ...»; the module never emits it.
SUPERSEDED = {
    'VPN-OWN-112': ('VPN-OWN-113',
                    'Отказ входа OpenVPN означает лимит входов аккаунта, а не плохой сервер. Сервер больше не исключается, новые входы ждут паузу '
                    '(VPN-OWN-111).',
                    'A refused OpenVPN login means the login limit of the account, not a bad server. The server is no longer excluded, new logins '
                    'wait for the pause (VPN-OWN-111).'),
}
# stage Б part 2 (review of the generated texts): advice that the generic class text would get wrong
ACTION_OVERRIDE = {
    # a12-111 codes review 01.12 (owner: the provider killed / changed a server must be a clear code with a clear owner action)
    'VPN-OWN-681': ('1. Ничего срочного: сеть работает через другие серверы. Иногда модуль сам берёт взамен сервер того же города.\n2. Чтобы убрать сервер из списка, выберите в GL (VPN → WireGuard → NordVPN) другой сервер и нажмите «Обновить из GL».\n3. Если других серверов не осталось, добавьте новые или резервного провайдера.',
                    '1. Nothing urgent: the network works through other servers. Sometimes the module takes a server of the same city instead by itself.\n2. To drop the server from the list, choose another one in GL (VPN → WireGuard → NordVPN) and press «Update from GL».\n3. If no other servers are left, add new ones or a reserve provider.'),
    'VPN-OWN-690': ('1. Ничего срочного: остальные серверы работают.\n2. Выберите в GL (VPN → WireGuard → NordVPN) этот сервер заново или другой и нажмите «Обновить из GL», тогда модуль возьмёт новый ключ.',
                    '1. Nothing urgent: the other servers work.\n2. Choose this server again or another one in GL (VPN → WireGuard → NordVPN) and press «Update from GL», then the module takes the new key.'),
    'VPN-OWN-068': ('Выберите сервер в GL заново и нажмите «Обновить из GL». Остальные серверы работают.',
                    'Choose the server again in GL and press «Update from GL». The other servers work.'),
    'VPN-OWN-100': ('Ничего делать не нужно: сервер вернётся сам, когда провайдер снова включит его (проверка раз в 6 часов). Если нужен сервер прямо сейчас, выберите другой.',
                    'Nothing to do: the server comes back by itself when the provider turns it on again (checked every 6 hours). If you need a server right now, choose another one.'),
    'VPN-OWN-055': ('1. Подождите: интернет вернётся с первым сервером, который ответит. Если есть резервный провайдер, сеть перейдёт на него.\n2. Если интернета нет долго, проверьте кабель интернет-провайдера, подписку VPN и число подключённых устройств.\n3. Серверы, отключённые провайдером (код VPN-OWN-681), замените в GL.',
                    '1. Wait: the internet returns with the first server that answers. If there is a reserve provider, the network moves to it.\n2. If there is no internet for long, check the cable of the internet provider, the VPN subscription and the number of connected devices.\n3. Replace servers taken out of service by the provider (code VPN-OWN-681) in GL.'),
    # a12-111 errdb-final (Nano efA2 D2): the page does not repeat the read by itself - the generic «temp» action («модуль повторит сам») is wrong
    'VPN-OWN-677': ('1. Нажмите «Повторить» в «Помощь › База ошибок» или в результатах поиска Помощи.\n2. Если не помогло - обновите страницу и '
                    'проверьте связь с роутером.\n3. Если повторяется - переустановите пакет той же версии (файл базы входит в пакет). VPN не затронут.',
                    '1. Press «Try again» in «Help › Error database» or in the Help search results.\n2. If it does not help, reload the page and check '
                    'the connection to the router.\n3. If it repeats, reinstall the package of the same version (the database file is part of the '
                    'package). The VPN is not affected.'),
    'VPN-OWN-466': ('1. Ничего не включайте вручную: VPN ведёт GL.\n2. Установите версию HomenS.AI, которая подходит для этой прошивки, или верните прежнюю прошивку GL с сохранением настроек.\n3. Нажмите «Проверить снова» в красной полосе страницы (или переустановите пакет).',
                    '1. Turn nothing on by hand: GL runs VPN.\n2. Install a HomenS.AI version that fits this firmware, or go back to the previous GL firmware keeping the settings.\n3. Press «Check again» in the red bar of the page (or install the package again).'),  # a12-108 fw
    'VPN-OWN-468': ('1. Дождитесь загрузки новой прошивки: настройки VPN в GL вернутся из копии сами, а интернет откроется, когда VPN в GL ответит.\n2. Если интернета нет долго, проверьте страницу VPN в GL. Снять блокировку можно по SSH: /etc/init.d/homensai-ov hold_release.\n3. Установите пакет HomenS.AI снова.',
                    '1. Wait for the new firmware to start: the VPN settings of GL come back from the copy by themselves, and the internet opens when the GL VPN answers.\n2. If there is no internet for long, check the VPN page of GL. The block can be removed over SSH: /etc/init.d/homensai-ov hold_release.\n3. Install the HomenS.AI package again.'),  # a12-108 fw
    # a12-107: the read-only flash - nothing the module or a setting can change; the flash must be repaired at a boot
    'VPN-OWN-388': ('1. Сохраните журнал.\n2. Установите ту же прошивку заново с сохранением настроек (сброс к заводским не нужен).\n3. Снова включите «Свой VPN».\nДо этого не выключайте роутер без необходимости.\nДля опытных, по SSH: sysupgrade -b сохраняет копию настроек в /tmp, затем sysupgrade с этой копией.',
                    '1. Save the log.\n2. Install the same firmware again keeping the settings (no factory reset is needed).\n3. Turn «Own VPN» on again.\nUntil then do not power the router off unless needed.\nFor experts, over SSH: sysupgrade -b saves a settings copy to /tmp, then sysupgrade with that copy.'),
    'VPN-OWN-389': ('Сначала установите ту же прошивку заново с сохранением настроек (подробно в коде VPN-OWN-388), затем повторите действие. Если интернета до этого нет, это защита от выхода мимо VPN.',
                    'Install the same firmware again keeping the settings first (details in the code VPN-OWN-388), then repeat the action. If there is no internet until then, this is the protection against traffic outside the VPN.'),
    # a12-98 (W-09 / B-06): the walk memory on flash - the generic «the module retries by itself» does not fit a damaged file or a failed write
    'VPN-OWN-335': ('Ничего делать не нужно. Если код появляется после каждой перезагрузки, память роутера, возможно, изношена: сохраните журнал и передайте его разработчику.',
                    'Nothing to do. If the code appears after every reboot, the router memory may be worn: save the log and send it to the developer.'),
    'VPN-OWN-336': ('Освободите место на роутере (Система › Программное обеспечение: удалите лишние пакеты). Запись повторится сама.',
                    'Free some space on the router (System › Software: remove packages you do not need). The write is repeated by itself.'),
    # A81-03: the package scripts / the orphaned boot service - the generic «turning the mode off» advice does not apply
    'VPN-OWN-233': ('Нажмите «Вернуть управление GL» на странице «Свой VPN», дождитесь выключения режима, затем удалите пакет '
                    'снова. Не удаляйте его принудительно.',
                    'Press «Return control to GL» on the «Own VPN» page, wait until the mode is off, then remove the package '
                    'again. Do not force the removal.'),
    'VPN-OWN-235': ('Установите пакет HomenS.AI снова (той же или новой версии): модуль сам продолжит работу или вернёт VPN в GL. Без пакета, по SSH: nft delete table inet homensai_ov_guard; sysctl -w net.ipv4.ip_forward=1 (после этого интернет идёт так, как настроен GL; проверьте VPN в GL).',
                    'Install the HomenS.AI package again (the same or a newer version): the module goes on by itself or gives VPN back to GL. Without the package, over SSH: nft delete table inet homensai_ov_guard; sysctl -w net.ipv4.ip_forward=1 (after that the internet goes the way GL is set up; check the GL VPN).'),
    'VPN-OWN-253': ('Чтобы мост работал, включите «Сначала все серверы своего протокола» (Настройки › Система › Экспертные настройки продукта › Детектор и датчики). Если нужен прежний порядок, выключите мост.',
                    'For the bridge to work, turn on «All servers of the protocol first» (Settings › System › Expert product settings › Detector and sensors). If you want the present order, turn the bridge off.'),  # a12-82 Fable -81 R6
    'VPN-OWN-140': ('Перезагрузите роутер вручную или разрешите ему перезагружаться самому в настройках. Данные о сбое сохранены для разработчика.',
                    'Reboot the router by hand or allow it to reboot itself in the settings. The data about the fault is saved for the developer.'),
    'VPN-OWN-142': ('Отключите и включите питание роутера. Если сеть снова зависает, передайте журнал разработчику.',
                    'Turn the router power off and on. If the network hangs again, send the log to the developer.'),
    'VPN-OWN-001': ('Ничего делать не нужно. Чтобы модуль вёл VPN сам, включите настройку «Свой VPN» и '
                    'подтвердите предупреждение.',
                    'Nothing to do. For the module to run VPN itself, turn on the «Own VPN» setting and confirm '
                    'the warning.'),
    'VPN-OWN-043': ('На обычном роутере ничего делать не нужно, VPN ведёт GL.',
                    'Nothing to do on an ordinary router, GL runs VPN.'),
    'VPN-OWN-044': ('Ничего не включайте вручную: модуль работает только на проверенных платах и прошивках. После '
                    'обновления прошивки дождитесь версии продукта, где она проверена.',
                    'Do not force anything: the module runs only on verified boards and firmware. After a firmware '
                    'update wait for a product version where it is verified.'),
    'VPN-OWN-045': ('Дождитесь версии HomenS.AI, где эта прошивка проверена. До этого VPN ведёт GL.',
                    'Wait for a HomenS.AI version where this firmware is verified. Until then GL runs VPN.'),
    'VPN-OWN-046': ('На этом роутере «Свой VPN» недоступен. VPN продолжает вести GL.',
                    '«Own VPN» is not available on this router. GL goes on running VPN.'),
    'VPN-OWN-047': ('Остановите Auto продукта (или дождитесь его остановки) — режим и Auto не работают одновременно.',
                    'Stop the product Auto (or wait until it stops) - the mode and Auto never run at the same time.'),
    'VPN-OWN-049': ('Выключите в GL аппаратное ускорение и ускорение потоков (flow offloading), затем включите «Свой VPN» снова.',
                    'Turn off hardware acceleration and flow offloading in GL, then turn «Own VPN» on again.'),
    'VPN-OWN-103': ('Откройте страницу «Свой VPN», проверьте настройки и сохраните их заново. До этого действует самая строгая защита.',
                    'Open the page «Own VPN», check the settings and save them again. Until then the strictest protection is in force.'),
    'VPN-OWN-110': ('Проверьте логин и пароль OpenVPN этого профиля в GL (у NordVPN — служебные данные, не пароль от '
                    'сайта). Модуль сам повторит после паузы.',
                    'Check the OpenVPN login and password of this profile in GL (for NordVPN - the service credentials, '
                    'not the website password). The module retries after a pause.'),
    'VPN-OWN-190': ('Откройте окно «Адреса линии»: «Взять прошлый свой список» и «Сохранить» привяжут его к этой линии, «Вернуться к списку GL» уберёт его. До этого линия идёт по списку GL.',
                    'Open the window «Lane addresses»: «Take the previous own list» and «Save» bind it to this lane, «Return to the GL list» '
                    'puts it away. Until then the lane runs with the GL list.'),
    'VPN-OWN-189': ('Откройте окно «Адреса линии», исправьте отмеченные строки или прочитайте список заново и сохраните ещё раз. Сам модуль '
                    'запись не повторяет.',
                    'Open the window «Lane addresses», correct the marked lines or read the list again, and save once more. The module '
                    'does not repeat the write itself.'),
    'VPN-OWN-112': ('Ничего делать не нужно: код недействителен (заменён на VPN-OWN-111 / VPN-OWN-113) и больше не '
                    'выдаётся.',
                    'Nothing to do: the code is invalid (replaced by VPN-OWN-111 / VPN-OWN-113) and no longer produced.'),
    'VPN-OWN-113': ('Подождите: модуль сам повторит вход после паузы (обычно 5, 10, 20, затем 30 минут). Если это длится часами, проверьте логин, пароль и число устройств аккаунта у провайдера.',
                    'Wait: the module logs in again by itself after the pause (usually 5, 10, 20, then 30 minutes). If it lasts for hours, check the login, the password and the number of devices of the account at the provider.'),
    'VPN-OWN-119': ('Исправьте логин или пароль OpenVPN в GL (без пробелов и переносов строки в начале и конце).',
                    'Fix the OpenVPN login or password in GL (no line breaks or control characters).'),
    'VPN-OWN-128': ('На этом роутере OpenVPN остаётся в GL. Сообщите разработчику модель и прошивку роутера.',
                    'On this router OpenVPN stays with GL. Tell the developer the router model and firmware.'),
    'VPN-OWN-129': ('Если хотите, чтобы VPN вёл модуль: включите настройку «Свой VPN» и подтвердите '
                    'предупреждение. Иначе ничего делать не нужно.',
                    'If you want the module to run VPN: turn on the «Own VPN» setting and confirm the warning. '
                    'Otherwise nothing to do.'),
    'VPN-OWN-130': ('Прочитайте предупреждение на странице режима и подтвердите его (галочка + «Подтверждаю»).',
                    'Read the warning on the mode page and confirm it (checkbox + «I confirm»).'),
    'VPN-OWN-132': ('Ничего делать не нужно: модуль сам убрал оставшиеся процессы. Если код повторяется после каждого '
                    'запуска — сообщите разработчику.',
                    'Nothing to do: the module removed the leftover processes itself. If the code repeats after every '
                    'start, report it to the developer.'),
    # a12-97 (review CRITIC-96 B-06): the generic «temp» text («the module retries by itself») contradicts these two causes
    'VPN-OWN-048': ('Подождите минуту. «Включить «Свой VPN»» сработает само (до 10 минут). «Вернуть управление GL» страница повторяет до 5 раз; если роутер всё ещё занят, нажмите ещё раз через минуту, ничего не изменено.',
                    'Wait a minute. «Enable «Own VPN»» works by itself (up to 10 minutes). The page repeats «Give control back to GL» up to 5 times; if the router is still busy, press it again in a minute, nothing is changed.'),
    'VPN-OWN-329': ('Чтобы выключить, снимите галочку «Разрешить «Свой VPN»» ещё раз или нажмите «Вернуть управление GL». Если снова не получается, проверьте сервер на странице VPN в GL.',
                    'To turn it off, untick «Allow «Own VPN»» again or press «Give control back to GL». If it fails again, check the server on the VPN page of GL.'),
    # a12-107 (errdb audit): the «temp» / «perm» class text contradicts the cause of these codes (the cause says «nothing to do» or names a developer defect)
    'VPN-OWN-360': ('Ничего делать не нужно: вход подождёт, пока провайдер закроет старое подключение (до нескольких минут). Остальные серверы пробуются сразу.',
                    'Nothing to do: the login waits until the provider closes the old connection (up to a few minutes). Other servers are tried at once.'),
    'VPN-OWN-361': ('Ничего делать не нужно: пароль верный, модуль пробует другие серверы.',
                    'Nothing to do: the password is fine, the module tries other servers.'),
    'VPN-OWN-380': ('Ничего делать не нужно. Если переключения прерываются часто, проверьте питание роутера (блок питания, удлинитель, розетку).',
                    'Nothing to do. If switches are cut often, check the power of the router (power supply, extension cable, socket).'),
    'VPN-OWN-382': ('VPN работает как обычно. Проверьте свободное место на роутере (Система › Программное обеспечение). Если код повторяется, передайте журнал разработчику.',
                    'VPN works as usual. Check the free space on the router (System › Software). If the code repeats, send the log to the developer.'),
    'VPN-OWN-383': ('Настройки менять не нужно, VPN работает дальше. Передайте разработчику строку журнала целиком.',
                    'No settings need changing, VPN goes on working. Send the whole log line to the developer.'),
    'VPN-OWN-387': ('Ничего делать не нужно, защита работает. Если код появляется при каждой загрузке, сообщите разработчику модель, прошивку и строку журнала.',
                    'Nothing to do, the protection works. If the code appears at every start, tell the developer the model, the firmware and the log line.'),
    # a12-86: the owner's enable waiting for a busy gate - the generic «temp» text («the module retries») is wrong for the final 311
    'VPN-OWN-310': ('Ничего делать не нужно: модуль включит режим сам, как только GL закончит переключение (не дольше 10 минут). '
                    'Чтобы отменить ожидание - «Вернуть управление GL». После перезагрузки роутера нажмите «Включить» снова.',
                    'Nothing to do: the module enables the mode by itself once GL has finished switching (at most 10 minutes). '
                    'To cancel the wait - «Give control back to GL». After a router reboot press «Enable» again.'),
    'VPN-OWN-311': ('Нажмите «Включить «Свой VPN»» ещё раз через минуту-две. Если повторяется, посмотрите на странице VPN в GL, не переключает ли GL туннели постоянно.',
                    'Press «Enable «Own VPN»» again in a minute or two. If it repeats, look at the VPN page of GL whether GL keeps switching tunnels.'),
}


def _drop_open_paren(t):
    """A title never ends inside an unclosed parenthesis: the parenthetical part is dropped."""
    while t.count('(') > t.count(')') and ' (' in t:
        t = t[:t.rindex(' (')].rstrip(' ,—-')
    return t


def title(text):
    """The first clause of the decoding. Stage Б part 2: a short label before a colon («Журнал:», «Загрузка:»,
    «Сторож:») keeps its next clause (six «Журнал» titles were identical); no unclosed parenthesis; long -> cut at a word
    (or before a parenthetical) with «…»."""
    parts = re.split(r'(?<=[^0-9])([:;.])(?:\s|$)', text, maxsplit=2)
    t = parts[0].strip()
    if len(parts) > 2 and parts[1] == ':' and len(t.split()) <= 2:
        t = t + ': ' + parts[2].strip()
        t = re.split(r'(?<=[^0-9])[;.](?:\s|$)', t, maxsplit=1)[0].strip()
    t = _drop_open_paren(t)
    if len(t) <= TITLE_MAX:
        return t
    cut = t[:TITLE_MAX].rsplit(' ', 1)[0].rstrip(',')
    short = _drop_open_paren(cut)
    if short != cut:
        return short
    for sep in (' — ', ' - '):  # a cut clause after a dash is dropped whole
        if sep in cut:
            return cut[:cut.rindex(sep)]
    return cut + '…'


# a94 B8 (A-05): a PRODUCT code (area INST, not VPN-OWN) that belongs to the own VPN mode: «Вернуть как было» is refused while the module
# mode is not off. Added to errors.VPN.json by main() (idempotent: replaced by its code); never deleted, never renumbered.
PRODUCT_RECORDS = [{
    'code': 'VPN-INST-186', 'number': '005-003-186', 'key': 'PREINSTALL_RESTORE_OWN_MODE_ON',
    'aliases': ['PREINSTALL-RESTORE-OWN-MODE-ON'], 'level': 'warn', 'audience': 'user',
    'title': {'ru': 'Сначала верните управление GL', 'en': 'Give control back to GL first'},
    'cause': {'ru': 'Сначала верните управление GL: режим «Свой VPN» включён. «Вернуть как было» восстанавливает только настройки GL и не '
                    'выключает модуль — после перезагрузки модуль снова забрал бы VPN у восстановленного GL. Ничего не изменено.',
              'en': 'Give control back to GL first: the «Own VPN» mode is on. «Restore as it was» restores only the GL settings and does not '
                    'turn the module off - after the reboot the module would take the VPN from the restored GL again. Nothing was changed.'},
    'action': {'ru': '1. Переключите «Свой VPN» → «GL» и дождитесь возврата управления GL.\n2. Повторите «Вернуть как было».',
               'en': '1. Switch «Own VPN» → «GL» and wait until control is back with GL.\n2. Press «Restore as it was» again.'},
    'retryable': True, 'help': 'errors/VPN-INST-186', 'since': '1.7.0', 'tags': ['auto-vpn', 'inst', 'service', 'translation-draft']}, {
    # a12-96 (review O2-01): the page found no RPC path that answers JSON (the GL nginx closes /ubus/ without the GL panel cookie and
    # LuCI's admin/ubus failed the same way) - said by the page instead of «first run» (ui/core.js rpcCall, ui/views.js noticesHTML)
    'code': 'VPN-RPC-040', 'number': '005-006-040', 'key': 'RPC_PATH_CLOSED',
    'aliases': ['RPC-PATH-CLOSED'], 'level': 'warn', 'audience': 'user',
    'title': {'ru': 'Путь RPC роутера закрыт', 'en': 'The router RPC path is closed'},
    'cause': {'ru': 'Страница не получила ответ службы роутера ни по пути /ubus/, ни по пути LuCI admin/ubus: вместо ответа пришла другая '
                    'страница (обычно вход в панель GL - nginx GL закрывает /ubus/ без входа в панель). Служба при этом может работать; '
                    'страница ничего не угадывает и ничего не меняет.',
              'en': 'The page got no answer of the router service on the path /ubus/ nor on the LuCI path admin/ubus: another page came '
                    'instead (usually the GL panel login - the GL nginx closes /ubus/ without a panel sign-in). The service itself may be '
                    'running; the page guesses nothing and changes nothing.'},
    'action': {'ru': '1. Войдите в панель GL (или заново в LuCI).\n2. Обновите страницу.\n3. Если не помогло, откройте «Помощь».',
               'en': '1. Sign in to the GL panel (or to LuCI again).\n2. Reload the page.\n3. If that does not help, open Help.'},
    'retryable': True, 'help': 'errors/VPN-RPC-040', 'since': '1.7.0', 'tags': ['auto-vpn', 'rpc', 'service', 'translation-draft']}, {
    # a12-97 (owner decision 27.11.2026 «модуль Авто задействовать не будем — отключи заглушкой»; review CRITIC-96 B-05): Auto is off in this
    # release - the page never starts it and the router refuses native_start (auto_control.start / control_request.start) while the package
    # ships /usr/share/homensai-vpn/auto-retired; the page says it as «VPN-INST-187 (005-003-187) — ...» (ui/core.js AUTO_RETIRED)
    'code': 'VPN-INST-187', 'number': '005-003-187', 'key': 'AUTO_RETIRED',
    'aliases': ['AUTO-RETIRED'], 'level': 'info', 'audience': 'user',
    'title': {'ru': 'Auto отключён в этой версии', 'en': 'Auto is off in this version'},
    'cause': {'ru': 'Auto отключён в этой версии по решению владельца: VPN ведёт GL с его собственными настройками или модуль «Свой VPN». '
                    'Запуск Auto не выполняется ни со страницы, ни по RPC (native_start), ни после возврата управления GL, ни после '
                    'перезагрузки. Ничего не изменено. Остановить Auto, оставшийся от старой версии, по-прежнему можно.',
              'en': 'Auto is off in this version by the owner\'s decision: GL runs VPN with its own settings, or the «Own VPN» module does. '
                    'Auto is not started from the page, over RPC (native_start), after control is given back to GL or after a reboot. '
                    'Nothing was changed. An Auto left running by an older version can still be stopped.'},
    'action': {'ru': '1. Ничего делать не нужно: VPN ведёт GL.\n2. Чтобы VPN вёл модуль HomenS.AI, включите «Свой VPN» переключателем режима.',
               'en': '1. Nothing to do: GL runs VPN.\n2. For the HomenS.AI module to run VPN, enable «Own VPN» with the mode switch.'},
    'retryable': False, 'help': 'errors/VPN-INST-187', 'since': '1.7.0', 'tags': ['auto-vpn', 'inst', 'service', 'translation-draft']}]


def _product_record(r):
    out = dict(r)
    for k in ('title', 'cause', 'action'):
        out[k] = {'ru': r[k]['ru'], 'uk': r[k]['en'], 'en': r[k]['en'], 'de': r[k]['en']}
    out['escalation'] = [{'to': 'self', 'when': 'всегда первым'},
                         {'to': 'ai', 'assistant': 'any', 'prompt': 'analyze-error/v1', 'data': ['code', 'app_version', 'os']}]
    return out


def _title(code, ru, en):
    """a94 B10: the generated titles, an override (TITLE_OVERRIDE) replacing the one that would be cut or hold journal words."""
    o = TITLE_OVERRIDE.get(code[len(ov_codes.PREFIX):]) or (None, None)
    return (o[0] or title(ru), o[1] or title(en))


def record(row):
    code, key, cls, ru, en = row
    num = ov_codes.CODES[code]['number']
    tr = lambda r, e: {'ru': r, 'uk': e, 'en': e, 'de': e}  # noqa: E731
    out = {'code': code, 'number': num, 'key': key.replace('-', '_'), 'aliases': [key], 'level': LEVEL[cls],
           'audience': 'user', 'title': tr(*_title(code, ru, en)), 'cause': tr(ru, en),
           'action': tr(*(ACTION_OVERRIDE.get(code) or ACTION[cls])),
           'escalation': [{'to': 'self', 'when': 'всегда первым'},
                          {'to': 'ai', 'assistant': 'any', 'prompt': 'analyze-error/v1',
                           'data': ['code', 'app_version', 'os']}],
           'retryable': cls == 'temp', 'help': 'errors/' + code, 'since': '1.7.0',
           'tags': ['auto-vpn', 'own-vpn', 'translation-draft']}
    if code in SUPERSEDED:  # a12-111 errdb audit: never deleted, marked (status / superseded_by / superseded_reason)
        by, rru, ren = SUPERSEDED[code]
        if by not in ov_codes.CODES:
            raise SystemExit('superseded %s: the replacement %s is not a module row' % (code, by))
        out.update(status='superseded', superseded_by=by, superseded_reason=tr(rru, ren), superseded_since='2.1.0-alpha12-70')
    return out


def main():
    path = VENDOR / 'errors.VPN.json'
    d = json.loads(path.read_text(encoding='utf-8'))
    ns = d['namespaces']['VPN']
    holder = [a for a, n in ns['area_numbers'].items() if n == NUMBER and a != AREA]
    if holder:
        raise SystemExit('area %s is held by %s (EXT-CONTRACT: 015 = VPN-OWN)' % (NUMBER, holder))
    ns['areas'][AREA] = AREA_TITLE
    ns['area_numbers'][AREA] = NUMBER
    others = [x for x in d['codes'] if not x['code'].startswith(ov_codes.PREFIX)]
    taken = {a for x in others for a in x.get('aliases', [])} | {x['code'] for x in others}
    clash = [r[1] for r in ov_codes.ROWS if r[1] in taken or r[0] in taken]
    if clash:
        raise SystemExit('module keys already used by other records: %s' % clash)
    mine = {r['code'] for r in PRODUCT_RECORDS}
    held = [x['code'] for x in others if x['code'] in mine and x.get('aliases') != [r['aliases'][0] for r in PRODUCT_RECORDS if r['code'] == x['code']][0:1]]
    if held:  # never overwrite another record: a new code takes a NEW number (owner rule)
        raise SystemExit('product code number already held by another record: %s' % held)
    others = [x for x in others if x['code'] not in mine]
    # keep the database order: each product record goes after the last record of its own area (INST, RPC), the module's at the end
    for r in PRODUCT_RECORDS:
        area = r['code'].rsplit('-', 1)[0] + '-'
        last = max((i for i, x in enumerate(others) if x['code'].startswith(area)), default=len(others) - 1)
        others = others[:last + 1] + [_product_record(r)] + others[last + 1:]
    d['codes'] = others + [record(r) for r in ov_codes.ROWS]
    path.write_bytes((json.dumps(d, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))
    lk = json.loads((VENDOR / 'errors.lock').read_text(encoding='utf-8'))
    lk['files']['errors.VPN.json'] = hashlib.sha256(path.read_bytes()).hexdigest()
    (VENDOR / 'errors.lock').write_bytes((json.dumps(lk, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))
    print('errors.VPN.json: area %s=%s, %d VPN-OWN records; errors.lock relocked' % (AREA, NUMBER, len(ov_codes.ROWS)))


if __name__ == '__main__':
    main()
