"""a12-72 (coordinator 23.11.2026, owner rule: every event = code + numeric code + decoding): the automatic return to the primary
(journal path RESTORING -> ROLLED-BACK) writes ONE log line with an existing code of the error database and its numeric code.
Lua twin: tests/lua/test_a1272_return_log.lua (same expected lines)."""
import json
from pathlib import Path
import sys
import unittest
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'files/usr/lib/homensai-vpn'))
import channel_model as CM  # noqa: E402

EXPECT={('PRIMARY-STABLY-RECOVERED','wireguard:p','openvpn:r'):
        'PRIMARY-STABLY-RECOVERED VPN-PAIR-170 (005-001-170): the primary channel works again and held steady, the return to it is done (reason PRIMARY-STABLY-RECOVERED; wireguard:p -> openvpn:r)',
        ('SOMETHING-ELSE','a','b'):
        'RESTORE-PRIMARY VPN-PAIR-180 (005-001-180): the return to the primary channel is done (reason SOMETHING-ELSE; a -> b)'}


class ReturnLog(unittest.TestCase):
    def test_lines(self):
        for args,line in EXPECT.items():self.assertEqual(CM.return_done_line(*args),line)

    def test_codes_exist_with_these_numbers(self):
        db=json.loads((HERE.parent.parent/'vendor/errors/errors.VPN.json').read_text(encoding='utf-8'))
        rows={x['code']:x for v in db.values() if isinstance(v,list) for x in v if isinstance(x,dict) and 'code' in x}
        for name,(tag,_) in CM.RETURN_LOG.items():
            code,number=tag.split()[0],tag.split('(')[1].rstrip(')')
            self.assertEqual(rows[code]['number'],number);self.assertIn(name,rows[code]['aliases'])

    def test_wired_into_both_twins(self):
        lib=HERE.parent/'files/usr/lib/homensai-vpn'
        self.assertIn('_return_done_line(decision[',(lib/'pair_auto.py').read_text(encoding='utf-8'))
        self.assertIn("return_done_line(decision.reason",(lib/'lua/pair.lua').read_text(encoding='utf-8'))


if __name__=='__main__':unittest.main()
