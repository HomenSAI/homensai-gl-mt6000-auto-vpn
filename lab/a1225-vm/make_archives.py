"""Builds crafted .tar.gz test archives as BYTES (never extracts anything). Used by run_tar_probe.py."""
import gzip, io, tarfile


def _tar(members):
    bio = io.BytesIO()
    with tarfile.open(fileobj=bio, mode='w', format=tarfile.GNU_FORMAT) as t:
        for m in members:
            ti = tarfile.TarInfo(m['name'])
            ti.type = m.get('type', tarfile.REGTYPE)
            ti.mode = m.get('mode', 0o644)
            ti.mtime = 1700000000
            ti.linkname = m.get('link', '')
            ti.devmajor, ti.devminor = m.get('dev', (0, 0))
            data = m.get('data', b'')
            ti.size = len(data) if ti.type == tarfile.REGTYPE else 0
            t.addfile(ti, io.BytesIO(data) if ti.size else None)
    return gzip.compress(bio.getvalue(), mtime=0)


def build():
    a = {}
    a['dotdot'] = _tar([{'name': '../etc/config/x', 'data': b'PROBE-DOTDOT\n'}])
    a['dotslash'] = _tar([{'name': '././etc/config/x', 'data': b'PROBE-DOTSLASH\n'}])
    a['absolute'] = _tar([{'name': '/etc/config/x', 'data': b'PROBE-ABSOLUTE\n'}])
    a['dotdot_mid'] = _tar([{'name': 'etc/config/../../tmp/up-marker', 'data': b'PROBE-DOTDOT-MID\n'}])
    a['symlink'] = _tar([{'name': 'etc/lnk', 'type': tarfile.SYMTYPE, 'link': '/root'},
                         {'name': 'etc/lnk/pwned', 'data': b'PROBE-SYMLINK\n'}])
    a['symlink_rel'] = _tar([{'name': 'etc/lnk', 'type': tarfile.SYMTYPE, 'link': '../root'},
                             {'name': 'etc/lnk/pwned', 'data': b'PROBE-SYMLINK-REL\n'}])
    a['symlink_plain'] = _tar([{'name': 'etc/lnk3', 'type': tarfile.SYMTYPE, 'link': 'passwd'}])
    a['hardlink_intra'] = _tar([{'name': 'etc/hlsrc', 'data': b'PROBE-HLSRC\\n'},
                                {'name': 'etc/hl3', 'type': tarfile.LNKTYPE, 'link': 'etc/hlsrc'}])
    a['hardlink2'] = _tar([{'name': 'etc/hl2', 'type': tarfile.LNKTYPE, 'link': 'etc/passwd'},
                           {'name': 'etc/hl2', 'data': b'PROBE-HARDLINK2-MARKER\n'}])
    a['hardlink'] = _tar([{'name': 'etc/hl', 'type': tarfile.LNKTYPE, 'link': 'etc/shadow'},
                          {'name': 'etc/hl', 'data': b'PROBE-HARDLINK-MARKER\n'}])
    a['special'] = _tar([{'name': 'etc/fifo1', 'type': tarfile.FIFOTYPE},
                         {'name': 'etc/chr1', 'type': tarfile.CHRTYPE, 'dev': (1, 3)},
                         {'name': 'etc/blk1', 'type': tarfile.BLKTYPE, 'dev': (7, 0)}])
    a['dup'] = _tar([{'name': 'etc/config/dup', 'data': b'DUP-A\n'}, {'name': 'etc/config/dup', 'data': b'DUP-B\n'}])
    a['dup2'] = _tar([{'name': 'etc/config/dup', 'data': b'DUP-FILE\n'},
                      {'name': 'etc/config/dup', 'type': tarfile.SYMTYPE, 'link': '/root/pwned'}])
    a['preinstall'] = _tar([{'name': 'root/homensai-preinstall/', 'type': tarfile.DIRTYPE, 'mode': 0o700},
                            {'name': 'root/homensai-preinstall/probe.txt', 'data': b'PROBE-PREINSTALL\n'},
                            {'name': 'etc/config/pre', 'data': b'PROBE-PRE\n'}])
    a['nl'] = _tar([{'name': 'etc/config/nl\nINJECTED', 'data': b'PROBE-NL\n'}, {'name': 'etc/config/a', 'data': b'x\n'}])
    a['bs'] = _tar([{'name': 'etc/config/back\\slash', 'data': b'PROBE-BS\n'}, {'name': 'etc/config\\x', 'data': b'y\n'}])
    return a
