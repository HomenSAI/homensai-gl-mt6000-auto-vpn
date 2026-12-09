"""Builds a trivial ipk (a1225-dummy) for the opkg lifecycle demo. usage: make_dummy_ipk.py VERSION OUT.ipk"""
import gzip, io, sys, tarfile


def tgz(files):
    bio = io.BytesIO()
    with tarfile.open(fileobj=bio, mode='w', format=tarfile.GNU_FORMAT) as t:
        for name, data, mode in files:
            ti = tarfile.TarInfo(name)
            ti.size = len(data); ti.mode = mode; ti.mtime = 1700000000
            ti.uid = ti.gid = 0; ti.uname = ti.gname = 'root'
            t.addfile(ti, io.BytesIO(data))
    return gzip.compress(bio.getvalue(), mtime=0)


def build(version):
    control = ('Package: a1225-dummy\nVersion: %s\nDepends: libc\nSection: base\nArchitecture: all\n'
               'Maintainer: lab\nDescription: disposable lab package\n' % version).encode()
    ctl = tgz([('./control', control, 0o644), ('./conffiles', b'/etc/config/a1225dummy\n', 0o644),
               ('./postinst', b'#!/bin/sh\necho POSTINST upgrade=$PKG_UPGRADE\nexit 0\n', 0o755),
               ('./prerm', b'#!/bin/sh\necho PRERM\nexit 0\n', 0o755)])
    data = tgz([('./etc/config/a1225dummy', b"config main 'main'\n\toption v '" + version.encode() + b"'\n", 0o600),
                ('./usr/bin/a1225-dummy', b'#!/bin/sh\necho dummy ' + version.encode() + b'\n', 0o755)])
    outer = io.BytesIO()
    with tarfile.open(fileobj=outer, mode='w', format=tarfile.GNU_FORMAT) as t:
        for n, d in (('./debian-binary', b'2.0\n'), ('./data.tar.gz', data), ('./control.tar.gz', ctl)):
            ti = tarfile.TarInfo(n)
            ti.size = len(d); ti.mode = 0o644; ti.mtime = 1700000000
            t.addfile(ti, io.BytesIO(d))
    return gzip.compress(outer.getvalue(), mtime=0)


if __name__ == '__main__':
    open(sys.argv[2], 'wb').write(build(sys.argv[1]))
