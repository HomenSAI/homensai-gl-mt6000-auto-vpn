# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-108: the recovery kit sources shipped in the package (router/files/usr/lib/homensai-ov/recovery): writes
KIT.json {version: the package version of VERSION.json, files: {name: sha256}} and hs-recover.sha256 (`sha256sum` format) of the kit
programs. The writer copies them to the stick (HSKIT, recovery/A and B); hs-recover.sh checks its own sha256 against the installed list
(and against the release signature hs-recover.sha256.sig when the release pipeline adds one - the pinned keys of /etc/homensai-vpn/keys).
Run: python router/ownvpn/kit_build.py   (test_ov_usb107 checks the files are current)."""
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
KIT = HERE.parent / 'files' / 'usr' / 'lib' / 'homensai-ov' / 'recovery'
FILES = ('hs-crypt.sh', 'hs-recover.sh', 'README-RECOVERY.txt')


def sha(p):
    return hashlib.sha256(p.read_bytes().replace(b'\r\n', b'\n')).hexdigest()


def build():
    ver = json.loads((ROOT / 'VERSION.json').read_text(encoding='utf-8-sig'))['application']['package_version']
    files = {n: sha(KIT / n) for n in FILES}
    kit = json.dumps({'version': ver, 'files': files}, sort_keys=True, indent=1) + '\n'
    lst = ''.join('%s  %s\n' % (files[n], n) for n in FILES)
    return kit, lst


def main():
    kit, lst = build()
    (KIT / 'KIT.json').write_text(kit, encoding='utf-8', newline='\n')
    (KIT / 'hs-recover.sha256').write_text(lst, encoding='utf-8', newline='\n')
    print('KIT.json + hs-recover.sha256: %s' % json.loads(kit)['version'])


if __name__ == '__main__':
    main()
