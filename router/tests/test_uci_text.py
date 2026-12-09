"""a12-13 CR-07 (code review 10.11.2026 No 7): `option fast_switch "0"` in double quotes did not turn the fast switch
off. One reader of the package config text (uci_text.py, Lua twin lua/uci_text.lua) for every quoting; the shared
cases (uci_text_cases.json) are replayed by tests/lua/test_uci_text.lua against the Lua twin."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
LIB=HERE.parent/'files/usr/lib/homensai-vpn'
sys.path.insert(0,str(LIB))
import uci_text  # noqa: E402
import flow_reset  # noqa: E402

DATA=json.loads((HERE/'uci_text_cases.json').read_text(encoding='utf-8'))
MAIN="config main 'main'\n"


class SharedCases(unittest.TestCase):
    def test_every_shared_case(self):
        for c in DATA['cases']:
            with self.subTest(c['name']):
                self.assertEqual(uci_text.option(c['text'],c['option']),c['value'])
                self.assertEqual(uci_text.off(c['text'],c['option']),c['off'])
                self.assertEqual(uci_text.on(c['text'],c['option']),c['on'])

    def test_the_cases_cover_every_quoting(self):
        names=' '.join(c['name'] for c in DATA['cases'])
        for word in ('single quotes','double quotes','bare word','other section'):self.assertIn(word,names)


class Readers(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.cfg=Path(self.tmp.name)/'homensai_vpn'

    def test_fast_switch_off_in_any_quoting(self):
        import native_switch as n
        with patch.object(n,'FAST_SWITCH_CONFIG',self.cfg):
            for line in ("option fast_switch '0'",'option fast_switch "0"','option fast_switch 0',"option fast_switch 'off'"):
                self.cfg.write_text(MAIN+'\t'+line+'\n');self.assertFalse(n.fast_switch_enabled(),line)
            self.cfg.write_text(MAIN+'\toption fast_switch "1"\n');self.assertTrue(n.fast_switch_enabled())
            self.cfg.write_text(MAIN+"\toption enabled '1'\nconfig profile 'x'\n\toption fast_switch '0'\n")
            self.assertTrue(n.fast_switch_enabled(),'an option of another section is not the owner switch')

    def test_lua_core_on_in_any_quoting(self):
        import native_switch as n
        core=Path(self.tmp.name)/'instant_switch.lua';core.write_text('-- core\n')
        with patch.object(n,'FAST_SWITCH_CONFIG',self.cfg),patch.object(n,'LUA_CORE',core):
            self.cfg.write_text(MAIN+'\toption lua_core "1"\n');self.assertTrue(n.lua_core_enabled())
            self.cfg.write_text(MAIN+"\toption lua_core '0'\n");self.assertFalse(n.lua_core_enabled())

    def test_flow_reset_off_in_any_quoting(self):
        self.assertFalse(flow_reset.enabled(MAIN+'\toption flow_reset "0"\n'))
        self.assertFalse(flow_reset.enabled(MAIN+"\toption flow_reset '0'\n"))
        self.assertTrue(flow_reset.enabled(MAIN+'\toption flow_reset "1"\n'))
        self.assertFalse(flow_reset.enabled(None))


if __name__=='__main__':unittest.main()
