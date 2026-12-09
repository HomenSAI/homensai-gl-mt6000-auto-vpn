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
AREA_TITLE = 'свой VPN-модуль: режим «Свой VPN» (туннели WireGuard/OpenVPN, kill switch, возврат к GL)'
LEVEL = {'info': 'info', 'temp': 'warn', 'perm': 'error'}
ACTION = {
    'info': ('Ничего делать не нужно: это обычное событие режима «Свой VPN».',
             'Nothing to do: a normal event of the «Own VPN» mode.'),
    'temp': ('Обычно ничего делать не нужно: модуль повторит сам, когда условия позволят (пауза, WAN, сервер). Если код '
             'повторяется долго — посмотрите туннели и серверы на странице режима.',
             'Usually nothing to do: the module retries by itself when the conditions allow (pause, WAN, server). If the '
             'code repeats for a long time, look at the tunnels and servers on the mode page.'),
    'perm': ('Нужно изменить настройки или данные (см. причину); пока этого нет, модуль это действие не повторяет. '
             'Выключение режима возвращает VPN под управление GL.',
             'A setting or the data must change (see the cause); until then the module does not repeat this action. '
             'Turning the mode off hands VPN back to GL.')}
TITLE_MAX = 90
# a94 B10 (A-15): the short title of a code whose generated title would be cut with «…» or would hold journal words (a complete plain
# sentence <= TITLE_MAX; None = the generated one stays). Keyed by the numeric tail of VPN-OWN-NNN. record() uses it.
TITLE_OVERRIDE = {
    '600': ('Админка GL: плашка «Свой VPN» и перехват кнопок VPN включены.', 'The GL admin page: the «Own VPN» note and the VPN button guard are on.'),  # a12-111 glui
    '601': ('Админка GL: плашка «Свой VPN» снята, все следы удалены.', 'The GL admin page: the «Own VPN» note is removed, no traces left.'),
    '602': ('Админка GL: плашку «Свой VPN» не удалось поставить, GL работает как обычно.', 'The GL admin page: the «Own VPN» note could not be installed, GL works as usual.'),
    '603': ('Админка GL: нажатие кнопки VPN перехвачено, GL свой VPN не менял.', 'The GL admin page: a VPN button press was caught, GL did not change its VPN.'),
    '604': ('Админка GL: плашка не получила состояние модуля «Свой VPN».', 'The GL admin page: the note did not get the «Own VPN» module state.'),
    '682': ('Ключ сервера NordVPN из базы не взят: настройка выключена.', 'The NordVPN server key was not taken from the database: the setting is off.'),  # codes review: two records shared one title
    '683': ('Ключ сервера NordVPN из базы не взят: нет ключа аккаунта в группе.', 'The NordVPN server key was not taken from the database: no account key in the group.'),
    '660': ('Аккаунт и его закрытый ключ удалены с роутера.', 'The account and its private key were removed from the router.'),  # a12-111 acct
    '661': ('Аккаунт не удалён: он ещё используется.', 'The account was not removed: it is still in use.'),  # a12-111 acct
    '662': ('Полоса создана владельцем на странице.', 'The owner created a lane on the page.'),  # a12-111 acct
    '663': ('Полоса не создана: ничего не записано.', 'The lane was not created: nothing was written.'),  # a12-111 acct
    '677': ('Файл базы ошибок не прочитан с роутера.', 'The error database file was not read from the router.'),  # a12-111 errdb-final
    '495': ('Новости и сведения о версиях получены через VPN.', 'The news and the version information were fetched through the VPN.'),  # a12-110 news
    '496': ('Новости и проверка обновлений не получены.', 'The news and the update check were not fetched.'),  # a12-110 news
    '497': ('Вышла новая версия HomenS.AI Auto VPN.', 'A new version of HomenS.AI Auto VPN is out.'),  # a12-110 news
    '520': ('Качество туннеля плохое, но он жив (потери или задержка выше порога).', 'The tunnel quality is bad but it is alive (loss or latency above the threshold).'),  # a12-110
    '521': ('Качество туннеля снова хорошее.', 'The tunnel quality is good again.'),  # a12-110
    '522': ('Плохое качество носителя засчитано как отказ: смена сервера по золотому правилу.', 'A bad carrier quality counted as a failure: a server change by the golden rule.'),  # a12-110
    '523': ('Туннель жив, но трафик почти не идёт (проверка скорости).', 'The tunnel is alive but almost no traffic passes (the speed check).'),  # a12-110
    '524': ('Проверка скорости не дала вывода: виноват адрес проверки.', 'The speed check gave no verdict: the check address is to blame.'),  # a12-110
    '525': ('Сигнал отказа по качеству или скорости не засчитан: лимит в час.', 'A quality or speed failure signal was not counted: the hourly limit.'),  # a12-110
    '526': ('Сводка: уведомления Telegram, задержанные лимитом за час.', 'Summary: the Telegram notices held by the hourly limit.'),  # a12-110
    '536': ('Износ флеш-памяти роутера достиг 70 % от оценочного ресурса.', 'The router flash wear reached 70 % of its estimated endurance.'),  # a12-111 wear
    '537': ('Износ флеш-памяти роутера достиг 90 %: подготовьте замену.', 'The router flash wear reached 90 %: prepare a replacement.'),
    '538': ('На флеш-памяти роутера стало больше плохих блоков.', 'The router flash has more bad blocks.'),
    '580': ('Новый аккаунт OpenVPN создан из файла .ovpn на странице.', 'A new OpenVPN account was created from an .ovpn file on the page.'),  # a12-111 ovpn import
    '581': ('Новый аккаунт OpenVPN не создан: нужны логин и пароль.', 'A new OpenVPN account was not created: a login and password are needed.'),
    '582': ('Этот поставщик больше не обслуживает OpenVPN (Mullvad).', 'This provider no longer serves OpenVPN (Mullvad).'),
    '583': ('Новый сеанс OpenVPN ждёт: предел одновременных сеансов аккаунта.', 'A new OpenVPN session waits: the account limit of simultaneous sessions.'),
    '584': ('Поставщик и тариф аккаунта OpenVPN заданы владельцем.', 'The owner set the provider and plan of the OpenVPN account.'),
    '586': ('Ждём N с после закрытия прошлой сессии, чтобы провайдер её отпустил.', 'Waiting N s after the previous session closed, so the provider lets it go.'),  # a12-111 sessgap
    '640': ('Научная тень детектора: запущено сравнение методов.', 'The detector science shadow: a comparison of the methods started.'),  # a12-111 shadow
    '641': ('Научная тень детектора: сравнение методов закончено.', 'The detector science shadow: the comparison of the methods ended.'),
    '642': ('Научная тень детектора приостановлена на час: слишком долгий шаг.', 'The detector science shadow is paused for an hour: a step took too long.'),
    '643': ('Научная тень детектора: файл статистики не прочитан, начата заново.', 'The detector science shadow: the statistics file was unreadable, started anew.'),
    '530': ('Журнал состояний: писатель копии на флеш запущен.', 'The state journal: the writer of the flash copy started.'),  # a12-111 glog
    '531': ('Журнал состояний: оборванный хвост после обрыва питания пропущен.', 'The state journal: a torn tail after a power cut was skipped.'),
    '532': ('Журнал состояний: бюджет записи на флеш за час исчерпан.', 'The state journal: the hourly flash write budget is reached.'),
    '533': ('Журнал состояний: копия отстала и пропустила записи.', 'The state journal: a copy fell behind and missed records.'),
    '534': ('Журнал состояний: запись на внутреннюю флеш не удалась.', 'The state journal: a write to the internal flash failed.'),
    '535': ('Журнал состояний: писатель копии на флеш завис и заменён.', 'The state journal: the flash copy writer hung and was replaced.'),
    '492': ('USB-флешка с журналами снова работает.', 'The USB stick with the logs works again.'),  # a12-109
    '493': ('Сторож флешки отключил автосон USB у выбранной флешки.', 'The stick watchdog switched the USB autosuspend of the chosen stick off.'),  # a12-109
    '494': ('Сторож флешки: выбранная флешка перестала отвечать.', 'The stick watchdog: the chosen stick stopped answering.'),  # a12-109
    '480': ('Прошивка роутера совместима с этой версией модуля «Свой VPN».', 'The router firmware is compatible with this «Own VPN» module version.'),  # a12-108 fw
    '465': ('Прошивка роутера изменилась и есть в списке совместимости.', 'The router firmware changed and is in the compatibility list.'),  # a12-108 fw
    '466': ('Прошивка роутера не проверена для этой версии: «Свой VPN» не работает.', 'The router firmware is not verified for this version: «Own VPN» does not work.'),  # a12-108 fw
    '467': ('Перед обновлением прошивки управление VPN вернулось GL.', 'Before the firmware upgrade VPN control went back to GL.'),  # a12-108 fw
    '468': ('Перед обновлением прошивки возврат управления GL не завершился.', 'Before the firmware upgrade the return of control to GL did not finish.'),  # a12-108 fw
    '469': ('Программы модуля нет: его сохранённая служба удалила себя.', 'The module program is gone: its kept service removed itself.'),  # a12-108 fw
    '051': ('Режим включён: LAN идёт через туннели модуля, VPN-клиент GL выключен.', 'The mode is on: the LAN goes through the module tunnels, the GL VPN client is off.'),
    '062': (None, 'The handshake is fresh, but the traffic probe through the tunnel fails.'),
    '066': ('После перехода пары удалены записи conntrack со старым адресом NAT.', 'After a pair switch the conntrack entries with the old NAT address were removed.'),
    '076': ('Новый сервер туннеля, поставленный без ожидания, ответил: действие засчитано.', 'The new server of a tunnel, set without waiting, answered: the action counts.'),
    '077': ('Новый сервер туннеля, поставленный без ожидания, не ответил и заблокирован.', 'The new server of a tunnel, set without waiting, did not answer and is blocked.'),
    '078': ('Адреса полосы загружены в набор nft одной транзакцией, DNS не перезапускался.', 'The lane addresses were loaded into the nft set in one transaction, DNS was not restarted.'),
    '082': ('Браузер или устройство с DNS-over-HTTPS спрашивает имена мимо DNS роутера.', 'A device with DNS-over-HTTPS asks names around the router DNS.'),
    '111': ('После отказа входа OpenVPN новые входы аккаунта ждут всё дольше, до 30 минут.', 'After a refused OpenVPN login the new logins of the account wait longer, up to 30 minutes.'),
    '145': ('Возврат к GL завершён по маршруту по умолчанию, VPN-клиент GL не поднялся.', 'The return to GL ended on the default route, the GL VPN client did not come up.'),
    '146': ('Независимый блок загрузки снять не удалось, снятие будет повторено.', 'The independent boot block could not be lifted, the lift will be repeated.'),
    '152': ('Пока режим включён, на роутере работают скрипты переключения VPN самого GL.', 'While the mode is on, the own VPN switching scripts of GL run on the router.'),
    '155': ('Имена серверов WireGuard из GL разрешены в IPv4-адреса при импорте.', 'The WireGuard server names from GL were resolved to IPv4 addresses at the import.'),
    '158': ('Управление возвращено GL, но состояние GL отличается от снятого при включении.', 'Control is back with GL, but the GL state differs from the one taken at enabling.'),
    '159': ('Перебор упавшего канала закончен: каждый сервер попробован, ни один не ответил.', 'The walk of the failed channel is over: every server was tried, none answered.'),  # a12-97: the Telegram title
    '172': ('Правило маршрутизации GL выключено в GL, но модуль берёт его данные.', 'A GL routing rule is off in GL, but the module still takes its data.'),
    '179': ('Выключенный или удалённый из линии сервер ещё держит туннель, модуль его сменит.', 'A server switched off or removed from the line still holds a tunnel, it will be changed.'),
    '180': ('Правка отклонена: у линии не осталось бы ни одного включённого сервера.', 'The change was refused: the line would have no enabled server left.'),
    '182': ('Ключ не похож на ключ WireGuard, либо личный и открытый ключ совпали.', 'The key does not look like a WireGuard key, or the private and public keys are the same.'),
    '195': ('Линия долго была без живых серверов своей страны и по вашей настройке ушла в другие.', 'The line had no live server of its country for long and, by your setting, left to others.'),
    '213': ('Правил маршрутизации модуля в ядре не хватало, они восстановлены сразу.', 'The routing rules of the module were missing in the kernel and were restored at once.'),
    '223': ('Копию настроек GL не удалось записать на флеш, включение отменено.', 'The copy of the GL settings could not be written to flash, the enable is cancelled.'),
    '229': ('Возврат в GL: блокировка сети модуля оставлена до подтверждения VPN GL.', 'Return to GL: the module network block stays until the GL VPN is confirmed.'),  # a12-97: the Telegram title
    '231': ('Блокировка снята владельцем без подтверждённого VPN GL, сеть идёт как в GL.', 'The block was removed by the owner without a confirmed GL VPN, the network goes as in GL.'),
    '235': ('При загрузке программы модуля нет, а настройки GL вернуть нельзя: сеть закрыта.', 'At boot the module program is absent and GL cannot be restored: the network stays closed.'),
    '254': ('Мост: сервер основного канала мигает, он получает обычный блок отказавшего.', 'The bridge: a server of the primary channel flaps and gets the usual block.'),
    '260': ('Держать страну: линия работает за границей, а дома нет подтверждённого сервера.', 'Hold the country: the line works abroad and no server at home is confirmed.'),
    '262': ('Программы модуля нет, настройки GL возвращены, блок загрузки держится до VPN GL.', 'The module program is gone, GL is restored, the boot block holds until the GL VPN.'),
    '280': ('Остальная VPN-подсистема GL выключена, чтобы при нашем VPN она не оживала.', 'The rest of the GL VPN subsystem is switched off so that it does not revive.'),
    '310': ('Включение ждёт: GL ещё переключает туннель, режим включится сам.', 'Enabling is waiting: GL is still switching a tunnel, the mode turns on by itself.'),
    '320': ('«Обновить из GL» добавило в копию модуля полосу, которой в копии не было.', '«Update from GL» added to the module copy a lane the copy had not.'),
    '321': ('Полоса удалена из копии модуля по команде владельца, в GL ничего не меняется.', 'The lane was removed from the module copy by the owner, nothing changes in GL.'),
    '323': ('Прежняя копия модуля сохранена в резервный файл перед заменой копии из GL.', 'The previous module copy was saved to a backup file before the copy is replaced from GL.'),
    # a95: the codes of the final review of -94 (F94-01 / F94-07 / B-10 / F94-06)
    '329': ('Выключение не выполнено: возврат к GL не завершился, разрешение «Свой VPN» оставлено.', 'Not turned off: the return to GL did not finish, the «Own VPN» permission stays.'),
    '330': ('Возврат к GL закончился, но снять разрешение «Свой VPN» не удалось.', 'The return to GL finished, but the «Own VPN» permission could not be withdrawn.'),
    '331': ('Запрос к модулю не выполнен: такого действия нет или запрос не разобран.', 'The request was not done: no such action or the request could not be read.'),
    '332': ('Выключение защиты аккаунта отклонено: нет подтверждения риска.', 'Switching the account protection off was refused: no risk confirmation.'),
    # a12-98 (E-31): the two «control is back with GL» codes are told apart in the title
    '058': ('Управление возвращено GL полностью: настройки GL из копии, объекты модуля сняты.', 'Control is back with GL in full: GL settings from the copy, the module objects removed.'),
    '162': ('Управление возвращено GL частично: часть VPN-клиентов GL не поднялась за 60 с.', 'Control is back with GL in part: some GL VPN clients did not come up within 60 s.'),
    # a12-97: the return to GL and the enable again
    '360': ('Вход OpenVPN на хост, где только что работал клиент GL, отложен.', "An OpenVPN login to a host GL's client has just used is put off."),
    '361': ('Отказ входа на хосте клиента GL - его живой сеанс, аккаунт без паузы.', "A refused login at the host of GL's client - its live session, no account pause."),
    '362': ('Оставшиеся туннели модуля удалены перед включением.', 'Tunnels of the module left from before were removed before the enable.'),
    '377': ('После возврата в GL модуль следит за клиентами GL правил LAN.', 'After the return to GL the module watches the GL clients of the LAN rules.'),  # a12-103
    '378': ('Отказ входа OpenVPN после загрузки - старый сеанс: повтор хоста без паузы.', 'A refused OpenVPN login after the boot - the old session: the host again, no pause.'),  # a12-103
    '380': ('Переход прерван отключением питания; загрузка его обработала.', 'A transition was cut by a power loss; the boot handled it.'),  # a12-103 flash
    '381': ('При загрузке убраны остатки недописанной записи на флеш.', 'At the boot the leftovers of an unfinished flash write were removed.'),  # a12-103 flash
    '382': ('Журнал переходов на флеше не записан.', 'The transition journal on flash was not written.'),  # a12-103 flash
    '383': ('Команда модуля отказана: аргумент нельзя передать оболочке; модуль работает дальше.', 'A module command was refused: an argument cannot go to the shell; the module goes on.'),  # a12-104
    '384': ('После передачи от GL ещё работал OpenVPN клиента GL - дождались или остановили.', 'After the hand-off from GL a GL OpenVPN client still ran - waited for or stopped.'),  # a12-104
    '385': ('Режим выключен: процесс модуля снял свою службу из procd (без ложного crash loop).', 'Mode off: the module process removed its service from procd (no false crash loop).'),  # a12-105 G-07
    '386': ('Обрыв питания при включении до изменений в GL: GL поднимает свой VPN сам.', 'Power cut at the enable before GL was changed: GL brings its VPN up itself.'),  # a12-106 E1
    '387': ('Блокировка загрузки не легла в nft - поставлена через iptables.', 'The boot block did not load in nft - set with iptables.'),  # a12-106 guard
    '388': ('Флеш роутера только для чтения: модуль работает из памяти, настройки не сохраняются.', 'The router flash is read-only: the module runs from memory, settings are not saved.'),  # a12-107
    '389': ('Флеш только для чтения: возврат к GL, включение или сохранение не выполнены.', 'The flash is read-only: the return to GL, the enable or the save was not run.'),  # a12-107
    '396': ('Журналы модуля пишутся на USB-флешку роутера.', "The module's logs are written to the router's USB stick."),  # a12-107 usb
    '397': ('USB-флешка с журналами пропала - запись как раньше.', 'The USB stick with the logs is gone - writing as before.'),  # a12-107 usb
    '398': ('На USB-флешке мало места для журналов - запись как раньше.', 'Too little room on the USB stick - writing as before.'),  # a12-107 usb
    '399': ('Выбрано «только флешка», но флешки нет - история только в RAM.', '«Stick only» is set, but there is no stick - history in RAM only.'),  # a12-107
    '400': ('USB-накопитель не смонтирован или его файловая система не подходит.', 'The USB drive is not mounted or its file system does not fit.'),  # a12-107 usb
    '401': ('USB-флешка смонтирована только для чтения - запись как раньше.', 'The USB stick is mounted read-only - writing as before.'),  # a12-107 usb
    '402': ('Ошибки файловой системы USB-флешки (или она не была отключена).', 'File-system errors on the USB stick (or it was not unmounted).'),  # a12-107
    '403': ('Ошибки ввода-вывода USB-флешки - флешка неисправна.', 'I/O errors of the USB stick - the stick is failing.'),  # a12-107 usb
    '404': ('USB-порт сбрасывает флешку: не хватает питания или плохой контакт.', 'The USB port resets the stick: not enough power or a bad contact.'),  # a12-107
    '405': ('USB-флешка пишет слишком медленно - запись на неё остановлена.', 'The USB stick writes too slowly - writing to it stopped.'),  # a12-107 usb
    '406': ('Вставлена другая USB-флешка - журналы продолжаются на ней.', 'Another USB stick is plugged in - the logs go on there.'),  # a12-107 usb
    '407': ('Флешка NTFS через FUSE: медленно, лучше exFAT.', 'An NTFS stick through FUSE: slow, exFAT is better.'),  # a12-107 usb
    '408': ('Внутренняя ошибка записи журналов на флешку - пропуск посчитан.', 'An internal error of the stick logs - the skip is counted.'),  # a12-107
    '409': ('Флешка для журналов выбрана, но не работает уже много часов.', 'The stick for the logs is chosen but has not worked for hours.'),  # a12-107
    '429': ('Копия настроек не записана на флешку: в ней похожее на секрет.', 'A settings copy was not written to the stick: it looks secret.'),  # a12-108 (d)
    '413': ('Вставлена неизвестная USB-флешка - она не используется до решения владельца.', 'An unknown USB stick is plugged in - it is not used until the owner decides.'),  # 30.11 a12-110
    '414': ('Выбор владельца о USB-флешке сохранён.', "The owner's choice about the USB stick is saved."),  # 30.11 a12-110
    '415': ('Выбор о USB-флешке не сохранён.', 'The choice about the USB stick was not saved.'),  # 30.11 a12-110
    '431': ('Проверка USB-флешки после неправильного отключения (fsck).', 'A check of the USB stick after an improper unmount (fsck).'),  # 30.11 a12-110
    '436': ('Флешка подготовлена: разделы HSKIT (exFAT) и HSDATA (ext4).', 'The stick is prepared: partitions HSKIT (exFAT) and HSDATA (ext4).'),  # a12-108
    '437': ('Подготовка флешки не удалась.', 'Preparing the stick failed.'),  # a12-108
    '461': ('Подготовка флешки не начата - на флешке ничего не изменено.', 'Preparing the stick did not start - nothing was changed.'),  # a12-108
    '462': ('Подготовка флешки начата.', 'Preparing the stick has started.'),  # a12-108
    '426': ('Аварийный комплект на флешке неполный или устарел.', 'The recovery kit on the stick is incomplete or old.'),  # a12-108
    '427': ('Аварийный комплект на флешке повреждён в обеих копиях.', 'The recovery kit on the stick is damaged in both copies.'),  # a12-108
    '439': ('Программа восстановления с флешки отработала.', 'The recovery program of the stick ran.'),  # a12-108
    '440': ('Восстановление с флешки отказано - ничего не изменено.', 'Recovery from the stick was refused - nothing was changed.'),  # a12-108
    '442': ('Одна из копий аварийного комплекта испорчена - вторая цела.', 'One copy of the recovery kit is damaged - the other is whole.'),  # a12-108
    '463': ('Создан ключ восстановления комплекта (закрытый - только под фразой).', 'The recovery key of the kit was created (private under the phrase).'),  # a12-108
    '464': ('Значение входа OpenVPN без подтверждения риска не сохранено.', 'An OpenVPN login value without the risk confirmation was not saved.'),  # a12-108
    '620': ("Флешка с меткой этого роутера снова принята сама (режим A).", "A stick with the mark of this router is taken again by itself (mode A)."),  # a12-111 stick trust
    '621': ("Новая или другая флешка ждёт решения владельца.", "A new or another stick waits for the owner."),  # a12-111 stick trust
    '622': ("Флешку заменили во время работы - запись на неё остановлена.", "The stick was swapped while in use - writing to it stopped."),  # a12-111 stick trust
    '623': ("PIN-код флешки изменён.", "The stick PIN is changed."),  # a12-111 stick trust
    '624': ("Неверный PIN-код флешки - действие не выполнено.", "A wrong stick PIN - the action was not done."),  # a12-111 stick trust
    '625': ("Слишком много неверных PIN-кодов - действия с флешкой на паузе.", "Too many wrong PINs - the stick actions are paused."),  # a12-111 stick trust
    '626': ("Действие с PIN-кодом флешки не выполнено.", "The stick PIN action was not done."),  # a12-111 stick trust
    '627': ("Код сброса PIN-кода отправлен в Telegram владельца.", "A PIN reset code was sent to the owner's Telegram."),  # a12-111 stick trust
    '628': ("Сообщение боту из чужого чата не принято как команда.", "A message to the bot from another chat was not taken as a command."),  # a12-111 stick trust
    '629': ("Режим доверия к флешкам изменён.", "The stick trust mode is changed."),  # a12-111 stick trust
    '630': ("INDEX.html или метка доверия не записаны на флешку.", "INDEX.html or the trust mark was not written to the stick."),  # a12-111 stick trust
    '631': ("Безопасное извлечение флешки.", "Safe removal of the stick."),  # a12-111 stick trust
    '632': ("Действие с флешкой требует PIN-код.", "The stick action needs the PIN."),  # a12-111 stick trust
    # a12-111 errdb audit (owner 01.12.2026 «ничего не пересекалось»): 370 and 460 had the same title «Возврат в GL» / «Return to GL»
    # (two codes, one name); the generated titles of 057/127/132/224/228/372 said different things in RU and EN or were broken
    '370': ('Возврат в GL: модуль сам снова поднял VPN GL.', "Return to GL: the module raised GL's VPN again by itself."),
    '460': ('Возврат в GL: VPN GL поднимается медленно.', "Return to GL: GL's VPN comes up slowly."),
    '057': ('Сторож: демон модуля молчит или пропал при включённом режиме — управление возвращается GL.', 'Watchdog: the module daemon is silent or gone with the mode on - control goes back to GL.'),
    '127': ('Сервер OpenVPN отказал не из-за пароля: хост не пробуется 180 с.', 'The OpenVPN server failed for a non-password reason: the host is not tried for 180 s.'),
    '132': ('Найдены и остановлены процессы OpenVPN от прежнего запуска модуля.', 'OpenVPN processes left over from an earlier run of the module were found and stopped.'),
    '224': ('Основная копия настроек GL повреждена или отсутствует: используется вторая.', 'The main copy of the GL settings is damaged or missing: the second one is used.'),
    '228': ('Включение отменено: в те же секунды принят (или принимался) Start Auto.', 'Enable cancelled: an Auto Start was accepted (or being accepted) in the same seconds.'),
    '372': ('Устаревшие записи прежнего состояния VPN GL отложены.', "Stale records of GL's former VPN state were moved aside."),
}
# a12-111 errdb audit (owner rule 22.11.2026: a code that became wrong is never deleted, it is marked «недействителен, заменён на X» with
# the reason and the link): {code: (replacement, reason RU, reason EN)} -> the record gets status 'superseded', superseded_by and
# superseded_reason, superseded_since (package format; errdb_build writes the 's' row of errdb.txt; the public ERROR-DATABASE schema has no
# status - there the record gets deprecated + replaced_by, codes/VPN/OWN.json). The row of
# ov_codes keeps its text «Недействителен, заменён на ...»; the module never emits it.
SUPERSEDED = {
    'VPN-OWN-112': ('VPN-OWN-113',
                    'С 2.1.0-alpha12-70 (урок 11, стенд X2, 22.11.2026): отказы входа OpenVPN - ограничение частоты входов аккаунта, хост '
                    'больше не исключается; новые входы ждут паузу аккаунта (VPN-OWN-111).',
                    'Since 2.1.0-alpha12-70 (lesson 11, stand X2, 22.11.2026): OpenVPN login refusals are a login rate limit of the account, '
                    'the host is no longer excluded; new logins wait the account pause (VPN-OWN-111).'),
}
# stage Б part 2 (review of the generated texts): advice that the generic class text would get wrong
ACTION_OVERRIDE = {
    # a12-111 codes review 01.12 (owner: the provider killed / changed a server must be a clear code with a clear owner action)
    'VPN-OWN-681': ('1. Ничего срочного: сервер убран из перебора, сеть работает через другие серверы канала (если модуль заменил его сервером того же города - это в поле swap).\n2. Чтобы убрать сервер из списка: в GL (VPN → WireGuard → NordVPN) выберите другой сервер и нажмите «Обновить из GL».\n3. Если серверов канала не осталось - добавьте другие серверы или резервного провайдера.',
                    '1. Nothing urgent: the server is out of the rotation and the network works through the other servers of the channel (if the module replaced it with a server of the same city, it is in the field swap).\n2. To drop the server from the list: in GL (VPN → WireGuard → NordVPN) choose another server and press «Update from GL».\n3. If no server is left in the channel, add other servers or a reserve provider.'),
    'VPN-OWN-690': ('1. Ничего срочного: сервер не используется, остальные серверы канала работают.\n2. В GL (VPN → WireGuard → NordVPN) выберите этот сервер заново или другой и нажмите «Обновить из GL» - модуль возьмёт текущий ключ из базы поставщика.',
                    '1. Nothing urgent: the server is not used, the other servers of the channel work.\n2. In GL (VPN → WireGuard → NordVPN) choose this server again or another one and press «Update from GL» - the module takes the current key from the provider database.'),
    'VPN-OWN-068': ('Смотрите поле reason: при key модуль скажет VPN-OWN-690, при удалённом сервере - VPN-OWN-681. В остальных случаях выберите сервер заново в GL и нажмите «Обновить из GL».',
                    'See the field reason: for key the module says VPN-OWN-690, for a removed server VPN-OWN-681. Otherwise choose the server again in GL and press «Update from GL».'),
    'VPN-OWN-100': ('Ничего делать не нужно: сервер станет доступен сам, когда поставщик вернёт его в работу (проверка раз в 6 часов). Если нужен он немедленно - выберите другой сервер.',
                    'Nothing to do: the server becomes available by itself when the provider brings it back (checked every 6 hours). If you need it at once, choose another server.'),
    'VPN-OWN-055': ('1. Подождите: перебор идёт, интернет вернётся с первым ответившим сервером; при включённом резервном провайдере сеть перейдёт на него (VPN-OWN-560).\n2. Если долго нет интернета: проверьте интернет самого роутера (кабель провайдера) и аккаунт VPN (подписка, предел сеансов, VPN-OWN-583/587).\n3. Выведенные поставщиком серверы (VPN-OWN-681) замените в GL.',
                    '1. Wait: the rotation goes on and the internet returns with the first server that answers; with a reserve provider on, the network moves to it (VPN-OWN-560).\n2. If there is no internet for long: check the router own uplink (provider cable) and the VPN account (subscription, session limit, VPN-OWN-583/587).\n3. Replace servers taken out of service by the provider (VPN-OWN-681) in GL.'),
    # a12-111 errdb-final (Nano efA2 D2): the page does not repeat the read by itself - the generic «temp» action («модуль повторит сам») is wrong
    'VPN-OWN-677': ('1. Нажмите «Повторить» в «Помощь › База ошибок» или в результатах поиска Помощи.\n2. Если не помогло - обновите страницу и '
                    'проверьте связь с роутером.\n3. Если повторяется - переустановите пакет той же версии (файл базы входит в пакет). VPN не затронут.',
                    '1. Press «Try again» in «Help › Error database» or in the Help search results.\n2. If it does not help, reload the page and check '
                    'the connection to the router.\n3. If it repeats, reinstall the package of the same version (the database file is part of the '
                    'package). The VPN is not affected.'),
    'VPN-OWN-466': ('1. Ничего не включайте вручную: VPN ведёт GL своим Kill Switch.\n2. Установите версию HomenS.AI, в списке совместимости которой есть эта прошивка, или верните прежнюю прошивку GL с сохранением настроек.\n3. Нажмите «Проверить снова» в красной полосе страницы (или переустановите пакет).',
                    '1. Do not switch anything on by hand: GL runs VPN with its own Kill Switch.\n2. Install a HomenS.AI version whose compatibility list has this firmware, or go back to the previous GL firmware keeping the settings.\n3. Press «Check again» in the red bar of the page (or reinstall the package).'),  # a12-108 fw
    'VPN-OWN-468': ('1. Дождитесь загрузки новой прошивки: сохранённая служба модуля сама вернёт настройки VPN GL из копии (VPN-OWN-234) и снимет блокировку, когда ответит VPN GL (VPN-OWN-262).\n2. Если сеть долго без интернета: проверьте VPN GL на странице GL; снять блокировку - по ssh /etc/init.d/homensai-ov hold_release.\n3. Установите пакет HomenS.AI снова.',
                    '1. Wait for the new firmware to boot: the kept module service gives the GL VPN settings back from the copy by itself (VPN-OWN-234) and lifts the block when the GL VPN answers (VPN-OWN-262).\n2. If the network stays without internet for long: check the GL VPN on the GL page; to lift the block over ssh: /etc/init.d/homensai-ov hold_release.\n3. Install the HomenS.AI package again.'),  # a12-108 fw
    # a12-107: the read-only flash - nothing the module or a setting can change; the flash must be repaired at a boot
    'VPN-OWN-388': ('Сохраните журнал, затем перезапишите ту же прошивку с сохранением настроек (sysupgrade -b сохраняет копию настроек в /tmp, затем sysupgrade с этой копией) - флеш пересоздаётся, настройки и адрес роутера остаются, сброс к заводским не нужен;'
                    ' после этого снова включите «Свой VPN». До ремонта модуль работает из памяти, '
                    'не выключайте роутер без необходимости.',
                    'Save the journal, then reflash the same firmware keeping the settings (sysupgrade -b saves a settings copy to /tmp, then sysupgrade with that copy) - the flash is rebuilt, the settings and the router address stay, no factory reset is needed;'
                    ' then turn «Own VPN» on again. Until the repair the module runs from memory; do not power the router off '
                    'unless needed.'),
    'VPN-OWN-389': ('Сначала исправьте флеш роутера (см. VPN-OWN-388: перезапись той же прошивки с сохранением настроек), затем '
                    'повторите действие. До этого Kill Switch и туннели модуля остаются; если в событии есть поле gl, LAN без интернета до ремонта - это защита от выхода мимо VPN.',
                    'Repair the router flash first (see VPN-OWN-388: reflash the same firmware keeping the settings), then repeat the '
                    'action. Until then the Kill Switch and the module tunnels stay; when the event has the field gl, the LAN has no internet until the repair - this guards against traffic past the VPN.'),
    # a12-98 (W-09 / B-06): the walk memory on flash - the generic «the module retries by itself» does not fit a damaged file or a failed write
    'VPN-OWN-335': ('Ничего делать не нужно: модуль уже работает с пустой памятью перебора. Если код появляется после каждой перезагрузки, '
                    'флеш роутера, возможно, изношен: сохраните журнал и передайте его разработчику.',
                    'Nothing to do: the module already works with an empty walk memory. If the code appears after every reboot, the router '
                    'flash may be worn: save the journal and pass it to the developer.'),
    'VPN-OWN-336': ('Освободите место на роутере (Система › Программное обеспечение: лишние пакеты; старые файлы в /overlay). Запись '
                    'повторится сама; пока она не удалась, после перезагрузки перебор продолжится по последней записанной копии.',
                    'Free some space on the router (System › Software: unneeded packages; old files in /overlay). The write is retried '
                    'by itself; until it succeeds, after a reboot the walk goes on from the last written copy.'),
    # A81-03: the package scripts / the orphaned boot service - the generic «turning the mode off» advice does not apply
    'VPN-OWN-233': ('Нажмите «Вернуть управление GL» на странице «Свой VPN», дождитесь выключения режима, затем удалите пакет '
                    'снова. Не удаляйте его принудительно.',
                    'Press «Return control to GL» on the «Own VPN» page, wait until the mode is off, then remove the package '
                    'again. Do not force the removal.'),
    'VPN-OWN-235': ('Установите пакет снова (той же или новой версии): модуль сам продолжит режим или вернёт GL. Без пакета - '
                    'по SSH: nft delete table inet homensai_ov_guard; sysctl -w net.ipv4.ip_forward=1 (после этого LAN идёт '
                    'по настройкам GL, проверьте VPN GL).',
                    'Install the package again (the same or a newer version): the module resumes the mode or returns GL by '
                    'itself. Without the package, over SSH: nft delete table inet homensai_ov_guard; sysctl -w '
                    'net.ipv4.ip_forward=1 (the LAN then follows the GL settings, check the GL VPN).'),
    'VPN-OWN-253': ('Чтобы мост работал, включите «Сначала серверы своего канала» (Настройки › Система › Экспертные настройки продукта › Детектор и датчики, server_first); или выключите мост, '
                    'если нужен прежний порядок.',
                    'For the bridge to work, turn on «Servers of the own channel first» (Settings › System › Expert settings of the product › Detector and sensors, server_first); or turn the '
                    'bridge off if the old order is wanted.'),  # a12-82 Fable -81 R6
    'VPN-OWN-140': ('Перезагрузите роутер вручную (или включите настройку «перезагрузка сторожем»); улики зависания '
                    'сохранены на флеш для разработчика.',
                    'Reboot the router by hand (or turn on the «watchdog reboot» setting); the hang evidence is saved to '
                    'flash for the developer.'),
    'VPN-OWN-142': ('Проверьте роутер: зависания повторяются после перезагрузок. Отключите и включите питание; улики на '
                    'флеше передайте разработчику.',
                    'Check the router: the hangs repeat after reboots. Power-cycle it and pass the evidence on flash to '
                    'the developer.'),
    'VPN-OWN-001': ('Ничего делать не нужно. Чтобы модуль вёл VPN сам, включите настройку «Свой VPN» и '
                    'подтвердите предупреждение.',
                    'Nothing to do. For the module to run VPN itself, turn on the «Own VPN» setting and confirm '
                    'the warning.'),
    'VPN-OWN-043': ('Режим на этом этапе включается только на стенде с меткой эксперимента; на обычном роутере ничего '
                    'делать не нужно — VPN ведёт GL.',
                    'At this stage the mode is enabled only on a test stand with the experiment mark; on a normal router '
                    'nothing to do - GL runs VPN.'),
    'VPN-OWN-044': ('Ничего не включайте вручную: модуль работает только на проверенных платах и прошивках. После '
                    'обновления прошивки дождитесь версии продукта, где она проверена.',
                    'Do not force anything: the module runs only on verified boards and firmware. After a firmware '
                    'update wait for a product version where it is verified.'),
    'VPN-OWN-045': ('Прошивка GL изменила свой VPN-скрипт: режим не включается, пока новая версия не проверена. VPN '
                    'продолжает вести GL.',
                    'The GL firmware changed its VPN script: the mode stays off until the new version is verified. GL '
                    'keeps running VPN.'),
    'VPN-OWN-046': ('В прошивке нет нужного инструмента (wg, nft или WireGuard ядра): режим недоступен на этом роутере. '
                    'VPN продолжает вести GL.',
                    'The firmware lacks a needed tool (wg, nft or kernel WireGuard): the mode is not available on this '
                    'router. GL keeps running VPN.'),
    'VPN-OWN-047': ('Остановите Auto продукта (или дождитесь его остановки) — режим и Auto не работают одновременно.',
                    'Stop the product Auto (or wait until it stops) - the mode and Auto never run at the same time.'),
    'VPN-OWN-049': ('Выключите в GL ускорение потоков (flow offloading / аппаратное ускорение): с ним правила режима '
                    'обходятся. Затем включите режим снова.',
                    'Turn off flow offloading (hardware acceleration) in GL: with it the mode '
                    'rules are bypassed. Then enable the mode again.'),
    'VPN-OWN-103': ('Сохраните настройки модуля заново на странице режима; до этого модуль работает в самом строгом '
                    'варианте и сам не включается.',
                    'Save the module settings again on the mode page; until then the module runs in its strictest '
                    'variant and never enables itself.'),
    'VPN-OWN-110': ('Проверьте логин и пароль OpenVPN этого профиля в GL (у NordVPN — служебные данные, не пароль от '
                    'сайта). Модуль сам повторит после паузы.',
                    'Check the OpenVPN login and password of this profile in GL (for NordVPN - the service credentials, '
                    'not the website password). The module retries after a pause.'),
    'VPN-OWN-190': ('Откройте окно «Адреса полосы»: «Взять прошлый свой список» и «Сохранить» привяжут его к этой полосе, «Вернуться к списку GL» '
                    'уберёт его. До этого полоса идёт по списку GL.',
                    'Open the window «Lane addresses»: «Take the previous own list» and «Save» bind it to this lane, «Return to the GL list» '
                    'puts it away. Until then the lane runs with the GL list.'),
    'VPN-OWN-189': ('Откройте окно «Адреса полосы», исправьте отмеченные строки или прочитайте список заново и сохраните ещё раз. Сам модуль '
                    'запись не повторяет.',
                    'Open the window «Lane addresses», correct the marked lines or read the list again, and save once more. The module '
                    'does not repeat the write itself.'),
    'VPN-OWN-112': ('Ничего делать не нужно: код недействителен (заменён на VPN-OWN-111 / VPN-OWN-113) и больше не '
                    'выдаётся.',
                    'Nothing to do: the code is invalid (replaced by VPN-OWN-111 / VPN-OWN-113) and no longer produced.'),
    'VPN-OWN-113': ('Подождите: модуль сам повторит вход после паузы (5 → 10 → 20 → 30 мин). Если повторяется часами — '
                    'проверьте логин/пароль и число устройств аккаунта у поставщика; серверы при этом не наказываются.',
                    'Wait: the module retries the login by itself after a pause (5 -> 10 -> 20 -> 30 min). If it repeats '
                    'for hours, check the login/password and the number of devices on the provider account; servers '
                    'are not penalised for this.'),
    'VPN-OWN-119': ('Исправьте логин или пароль OpenVPN в GL (без переводов строки и управляющих символов).',
                    'Fix the OpenVPN login or password in GL (no line breaks or control characters).'),
    'VPN-OWN-128': ('На этом роутере OpenVPN модулем не ведётся (нет nixio/luasocket); VPN-туннели OpenVPN остаются у '
                    'GL. Сообщите разработчику модель и прошивку.',
                    'On this router the module cannot drive OpenVPN (no nixio/luasocket); the OpenVPN tunnels stay with '
                    'GL. Report the model and firmware to the developer.'),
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
    'VPN-OWN-048': ('Подождите минуту и повторите нажатие: само повторяется только «Включить «Свой VPN»» (VPN-OWN-310, не дольше 10 минут). '
                    '«Вернуть управление GL» страница повторяет сама до 5 раз и показывает «модуль занят, повтор n/5»; если и тогда занято, '
                    'нажмите его ещё раз через минуту - возврат не начинался, ничего не изменено.',
                    'Wait a minute and press again: only «Enable «Own VPN»» is retried by itself (VPN-OWN-310, at most 10 minutes). '
                    '«Give control back to GL» is repeated by the page up to 5 times with «the module is busy, repeat n/5»; if it is still '
                    'busy, press it again in a minute - the return did not begin, nothing was changed.'),
    'VPN-OWN-329': ('Сам модуль выключение не повторяет: «Свой VPN» продолжает работать. Чтобы выключить, снимите галочку «Разрешить «Свой VPN»» '
                    'ещё раз или нажмите «Вернуть управление GL»; если возврат снова откатывается - посмотрите код результата (cause) и '
                    'состояние туннелей GL.',
                    'The module does not repeat the turn-off by itself: «Own VPN» keeps working. To turn it off, untick «Allow «Own VPN»» '
                    'again or press «Give control back to GL»; if the return rolls back again, look at the result code (cause) and the '
                    'state of the GL tunnels.'),
    # a12-107 (errdb audit): the «temp» / «perm» class text contradicts the cause of these codes (the cause says «nothing to do» or names a developer defect)
    'VPN-OWN-360': ('Ничего делать не нужно: вход на этот хост просто ждёт, пока поставщик закроет старый сеанс клиента GL (не дольше нескольких минут); '
                    'остальные серверы берутся сразу.',
                    'Nothing to do: the login to this host just waits until the provider closes the old session of the GL client (a few minutes at most); '
                    'the other servers are taken at once.'),
    'VPN-OWN-361': ('Ничего делать не нужно: это живой сеанс клиента GL, а не неверный пароль; хост отложен, перебор идёт дальше, аккаунт не на паузе.',
                    'Nothing to do: this is the live session of the GL client, not a wrong password; the host is put off, the walk goes on, the account is not paused.'),
    'VPN-OWN-380': ('Ничего делать не нужно: загрузка уже довела переход до безопасного состояния. Если переходы прерываются часто - проверьте '
                    'питание роутера (блок питания, удлинитель, розетку).',
                    'Nothing to do: the boot already brought the transition to a safe state. If transitions are cut often, check the '
                    'power of the router (power supply, extension cord, socket).'),
    'VPN-OWN-382': ('Проверьте свободное место на роутере (Система › Программное обеспечение, /overlay) и состояние флеша. Переход при этом '
                    'идёт как обычно; запись повторится при следующем переходе. Если код повторяется - сохраните журнал и передайте разработчику.',
                    'Check the free space on the router (System › Software, /overlay) and the state of the flash. The transition goes on as '
                    'usual; the write is tried again at the next transition. If the code repeats, save the journal and pass it to the developer.'),
    'VPN-OWN-383': ('Настройки менять не нужно, модуль работает дальше. Это ошибка программы модуля: сохраните строку журнала целиком и '
                    'передайте её разработчику.',
                    'No setting needs a change, the module goes on. This is a defect of the module program: save the whole log line and '
                    'pass it to the developer.'),
    'VPN-OWN-387': ('Ничего делать не нужно: блокировка уже работает через iptables и снимется сама вместе с обычной. Если код повторяется на '
                    'каждой загрузке - сообщите разработчику строку журнала, модель и прошивку роутера.',
                    'Nothing to do: the block already works through iptables and is lifted by itself with the usual one. If the code repeats at '
                    'every boot, report the log line, the model and the firmware of the router to the developer.'),
    # a12-86: the owner's enable waiting for a busy gate - the generic «temp» text («the module retries») is wrong for the final 311
    'VPN-OWN-310': ('Ничего делать не нужно: модуль включит режим сам, как только GL закончит переключение (не дольше 10 минут). '
                    'Чтобы отменить ожидание - «Вернуть управление GL». После перезагрузки роутера нажмите «Включить» снова.',
                    'Nothing to do: the module enables the mode by itself once GL has finished switching (at most 10 minutes). '
                    'To cancel the wait - «Give control back to GL». After a router reboot press «Enable» again.'),
    'VPN-OWN-311': ('Нажмите «Включить полное управление» ещё раз через минуту-две, когда GL закончит переключение. Модуль сам '
                    'больше не повторяет. Если код повторяется - проверьте, не переключает ли GL туннели постоянно (страница VPN GL).',
                    'Press «Enable full control» again in a minute or two, once GL has finished switching. The module does not '
                    'retry any more by itself. If the code repeats, check whether GL keeps switching tunnels (the GL VPN page).'),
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
