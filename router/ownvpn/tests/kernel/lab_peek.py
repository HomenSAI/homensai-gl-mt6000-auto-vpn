#!/usr/bin/env python3
# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Lab debugging helper (stage A): brings the lab up, imports, runs `enable` killed right after step N (lab hook
OV_LAB_KILL_AFTER), waits, then prints the live WireGuard / nft / route picture of the router netns.
  python3 lab_peek.py py|lua <N> [seconds]"""
import sys
import time

import kernel_suite as K


def main(argv):
    K.IMPL = argv[1]
    n, wait = argv[2], float(argv[3]) if len(argv) > 3 else 3
    K.lab_up()
    try:
        K.CUR = {'name': 'peek', 'checks': [], 'log': [], 'measured': {}}
        print(K.ov('import')[1])
        rc, out, err = K.ov('enable', env={'OV_LAB_KILL_AFTER': n})
        print('enable rc', rc, out, err[-400:])
        time.sleep(wait)
        for cmd in ['wg show all', 'wg show all dump', 'nft list table inet homensai_ov', 'ip rule',
                    'ip route show table 5201', 'ip -d link show ovw1', 'ip addr show ovw1']:
            rc, out, err = K.sh(['sh', '-c', cmd], ns='r')
            print('### r: ' + cmd + '\n' + out + err)
        for srv in ('sa1',):
            rc, out, err = K.sh(['wg', 'show', 'all'], ns=srv)
            print('### %s: wg show all\n' % srv + out + err)
        print('### events\n' + open(K.RAM + '/events.log').read()[-3000:])
    finally:
        for p in K.PROCS:
            p.kill()


if __name__ == '__main__':
    main(sys.argv)
