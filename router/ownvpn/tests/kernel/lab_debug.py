#!/usr/bin/env python3
# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Lab debugging helper (Ф3): brings the lab up, runs the named scenarios of kernel_suite, then prints the router's nft
table, rules, lane table, counters and the module's events - for a failed check that needs the live picture.
  python3 lab_debug.py --impl py|lua scenario[,scenario] [shell commands to run in netns r after them ...]"""
import sys

import kernel_suite as K


def main(argv):
    impl, names, extra = argv[1], argv[2].split(','), argv[3:]
    K.IMPL = impl
    K.lab_up()
    try:
        for fn in K.ORDER:
            if fn.scenario in names or fn.scenario == 'enable':
                K.CUR = {'name': fn.scenario, 'checks': [], 'log': [], 'measured': {}}
                print('== ' + fn.scenario, flush=True)
                try:
                    fn()
                except Exception as e:  # noqa: BLE001
                    print('RAISED', repr(e))
        for cmd in ['nft list table inet homensai_ov', 'ip rule', 'ip route show table 5202', 'ip route show table 5201',
                    'conntrack -L -p udp --orig-dst 203.0.113.10'] + extra:
            rc, out, err = K.sh(['sh', '-c', cmd], ns='r')
            print('### r: ' + cmd + '\n' + out + err)
        rc, out, err = K.sh(['nft', 'list', 'table', 'inet', 'lab_isp'], ns='net')
        print('### net lab_isp\n' + out)
        print('### events\n' + open(K.RAM + '/events.log').read()[-4000:])
    finally:
        for p in K.PROCS:
            p.kill()


if __name__ == '__main__':
    main(sys.argv)
