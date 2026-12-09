HomenS.AI - аварийный комплект на USB-флешке / recovery kit on the USB stick
==========================================================================

RU
--
Эта папка (раздел HSKIT, HomenSAI/<имя роутера>/recovery) - аварийный комплект модуля «Свой VPN».
Он ведётся, только если вы сами включили «Журналы на USB-флешку». Две копии A и B: модуль пишет новую
версию сначала в одну копию, вторую - не раньше чем через 10 минут и только после проверки первой, поэтому
хотя бы одна копия всегда цела. MANIFEST.txt каждой копии перечисляет файлы с их sha256.

Проверить комплект (ничего не меняет), по ssh на роутере:
  sh /usr/lib/homensai-ov/recovery/hs-recover.sh --check --kit /tmp/mountd/disk1_part1/HomenSAI/<имя роутера>/recovery
Если пакет на роутере не работает - можно запустить копию с флешки:
  sh /tmp/mountd/disk1_part1/HomenSAI/<имя роутера>/recovery/A/hs-recover.sh --check
Программа сама скажет, доказана ли её подлинность (auth=signed - подпись выпуска, auth=installed - совпадает с
установленным пакетом, auth=kit-list - совпадает только со списком на самой флешке: только проверка, auth=unproven -
не доказана: тогда она ничего не меняет).

Фраза восстановления защищает комплект. Флешке нельзя доверять саму по себе: кто угодно может подменить на ней файлы
и пересчитать их sha256. Поэтому любое изменение роутера требует вашей фразы восстановления (той, что вы ввели на
странице, «Ключ восстановления…»). Из фразы роутер один раз, при создании ключа, получил ключ проверки
k_auth = PBKDF2-HMAC-SHA256(фраза, соль, 200000 повторов, 32 байта) и хранит его только во внутренней памяти
(/etc/homensai-ov/kit-auth.key, права 0600; на флешку он не пишется никогда; в резервную копию sysupgrade -b он попадает
вместе с /etc - она остаётся вашей). Модуль кладёт соль в MANIFEST.txt (строка «auth <16 hex>») и подписывает
MANIFEST.txt: MANIFEST.mac = HMAC-SHA256(k_auth, MANIFEST.txt). Программа восстановления перед ЛЮБЫМ изменением
получает k_auth из вашей фразы и соли, сверяет MANIFEST.mac, затем копирует каждый нужный файл в RAM и сверяет его
sha256 с подписанным манифестом - и работает только с этой копией. Без фразы работает только --check.
Отказы (VPN-OWN-440, ничего не изменено): why=unsigned - комплект не защищён фразой (ключ восстановления ещё не создан:
--check так и пишет «комплект не защищён фразой»); why=phrase - не указан --passfile; why=kit-auth - фраза неверна или
манифест на флешке изменён; why=kit-bad - файл не совпал с подписанным манифестом. Новая фраза (новый ключ на странице)
- модуль заново подписывает комплект при следующей проверке комплекта (до часа). Соль 8 байт - столько берёт openssl enc
(ключ = первые 32 байта вывода «openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -md sha256 -S <соль> -P»).

Режимы восстановления (каждый сначала проверяет и отказывает, ничего не меняя; каждому нужна фраза):
  --mode package --passfile ФАЙЛ  переустановить пакет из комплекта (нужен package.ipk)
  --mode config --passfile ФАЙЛ   состояние модуля из module.tgz.hse (служба останавливается и сама не запускается)
  --mode full --passfile ФАЙЛ     прошивка + настройки (нужны firmware.tar и cfg.tgz.hse; прошивку модуль
                                  в комплект с флешки не берёт - сейчас этот режим отказывает why=missing)
Зашифрованные копии открываются ключом key.pem комплекта под вашей фразой восстановления: ФАЙЛ - файл с этой фразой
(в RAM, например /tmp/pass; удалите его после). Шифрование - X25519 + AES-256-CBC + HMAC-SHA256 через OpenSSL роутера
(hs-crypt.sh); нет openssl - отказ why=crypto, неверная фраза или испорченная копия - отказ why=key.
Формат зашифрованного файла .hse (текст): строки
  HSENC1
  eph <base64 открытого ключа X25519 (DER), свежего для каждого файла>
  iv <32 шестнадцатеричных знака>
  mac <64 шестнадцатеричных знака>
  --
  <шифротекст в base64, одной строкой>
Общий секрет = X25519(ваш закрытый ключ key.pem, eph); k_enc = SHA256(секрет || "hs-enc-v1"),
k_mac = SHA256(секрет || "hs-mac-v1"); данные - AES-256-CBC (k_enc, iv). Метка mac = HMAC-SHA256(k_mac, iv как текст из
32 шестнадцатеричных знаков || сырые байты шифротекста); она проверяется ДО расшифровки. Выход hs-crypt.sh 4 (метка не
совпала: неверная фраза или испорченный файл) -> отказ VPN-OWN-440 why=key; выход 3 (нет openssl) -> why=crypto.
Комплект старше 7 дней или от другой версии пакета требует --accept-stale; другая прошивка - --accept-firmware.
Программа никогда не стирает внутреннюю память, не делает сброс на заводские, не меняет адрес LAN, не включает Auto.
Секреты (ключи VPN, пароли, токены) на флешку в открытом виде не пишутся никогда.

EN
--
This folder (partition HSKIT, HomenSAI/<router name>/recovery) is the recovery kit of the «Own VPN» module.
It is kept only when you switched «Logs on a USB stick» on yourself. Two copies A and B: the module writes a new
version to one copy first and to the other one not earlier than 10 minutes later and only after checking the first,
so at least one copy is always whole. MANIFEST.txt of each copy lists the files with their sha256.

Check the kit (changes nothing), over ssh on the router:
  sh /usr/lib/homensai-ov/recovery/hs-recover.sh --check --kit /tmp/mountd/disk1_part1/HomenSAI/<router name>/recovery
If the package on the router does not work, the copy on the stick can run:
  sh /tmp/mountd/disk1_part1/HomenSAI/<router name>/recovery/A/hs-recover.sh --check
The program says whether its authenticity is proven (auth=signed - the release signature, auth=installed - the same as
the installed package, auth=kit-list - the same only as the list on the stick itself: check only, auth=unproven - not
proven: then it changes nothing).

The recovery phrase protects the kit. A stick cannot be trusted by itself: anybody can replace files on it and compute
their sha256 again. So every change of the router needs your recovery phrase (the one you typed on the page, «Recovery
key…»). From the phrase the router made once, at the key creation, the check key
k_auth = PBKDF2-HMAC-SHA256(phrase, salt, 200000 iterations, 32 bytes) and keeps it only in the internal memory
(/etc/homensai-ov/kit-auth.key, mode 0600; never written to the stick; a sysupgrade -b backup takes it with /etc - that
backup stays yours). The module puts the salt into MANIFEST.txt (the line «auth <16 hex>») and signs MANIFEST.txt:
MANIFEST.mac = HMAC-SHA256(k_auth, MANIFEST.txt). Before ANY change the recovery program derives k_auth from your phrase
and the salt, checks MANIFEST.mac, then copies every file it needs to RAM, checks its sha256 against the signed manifest
and uses only that copy. Without the phrase only --check runs.
Refusals (VPN-OWN-440, nothing changed): why=unsigned - the kit is not protected by the phrase (no recovery key yet:
--check says «the kit is not protected by the recovery phrase»); why=phrase - no --passfile; why=kit-auth - a wrong
phrase or the manifest on the stick was changed; why=kit-bad - a file differs from the signed manifest. A new phrase (a new
key on the page) - the module signs the kit again at the next kit look (up to an hour). The salt has 8 bytes - what
openssl enc takes (the key = the first 32 bytes of «openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -md sha256 -S <salt> -P»).

Recovery modes (each checks first and refuses without changing anything; each needs the phrase):
  --mode package --passfile FILE  reinstall the package from the kit (needs package.ipk)
  --mode config --passfile FILE   the module state from module.tgz.hse (the service is stopped and never started by itself)
  --mode full --passfile FILE     firmware + settings (needs firmware.tar and cfg.tgz.hse; the module never takes
                                  a firmware into the kit from the stick - this mode refuses why=missing for now)
The encrypted copies open with the kit key key.pem under your recovery phrase: FILE is a file with that phrase
(in RAM, for example /tmp/pass; remove it afterwards). The encryption is X25519 + AES-256-CBC + HMAC-SHA256 with the
router's OpenSSL (hs-crypt.sh); no openssl - refused why=crypto, a wrong phrase or a damaged copy - refused why=key.
The format of an encrypted .hse file (text): the lines
  HSENC1
  eph <base64 of the X25519 public key (DER), fresh for every file>
  iv <32 hex characters>
  mac <64 hex characters>
  --
  <the ciphertext in base64, one line>
Shared secret = X25519(your private key key.pem, eph); k_enc = SHA256(shared || "hs-enc-v1"),
k_mac = SHA256(shared || "hs-mac-v1"); the data is AES-256-CBC (k_enc, iv). The tag mac = HMAC-SHA256(k_mac, the iv as the
text of its 32 hex characters || the raw ciphertext bytes); it is checked BEFORE decrypting. hs-crypt.sh exit 4 (the tag
does not match: a wrong phrase or a damaged file) -> refused VPN-OWN-440 why=key; exit 3 (no openssl) -> why=crypto.
A kit older than 7 days or of another package version needs --accept-stale; another firmware needs --accept-firmware.
The program never erases the internal memory, never resets to factory, never changes the LAN address, never starts Auto.
Secrets (VPN keys, passwords, tokens) are never written to the stick in clear text.
