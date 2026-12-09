# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a12-40 (settings audit S2 X4): inventory.lua читает lanes_auto / lanes_character до длины, которую разрешают писатели
(setup_config.response_payload: 8 полос по 9 цифр; character '<id>:stable' = 16 знаков, до 135 с пробелами). Раньше предел
был 120, и допустимая запись читалась как '' (настройка «пропадала» после сохранения)."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE=Path(__file__).resolve().parent
LIB=HERE.parent/'files/usr/lib/homensai-vpn'
LUA=shutil.which('lua5.1')
WRAPPER="""package.preload['uci']=function()
  local main={['.name']='main',['.type']='main',enabled='1',lanes='1',lanes_auto=arg[2],lanes_character=arg[3]}
  return {cursor=function()return {foreach=function(_,package,kind,fn)
    if package=='homensai_vpn' and (not kind or kind=='main') then fn(main) end
  end}end}
end
dofile(arg[1])
"""


def read(auto,character):
    with tempfile.TemporaryDirectory() as directory:
        wrapper=Path(directory)/'wrap.lua';wrapper.write_text(WRAPPER,encoding='utf-8')
        out=subprocess.check_output([LUA,str(wrapper),str(LIB/'inventory.lua'),auto,character],text=True)
    return json.loads(out)['settings']


@unittest.skipUnless(LUA,'Lua 5.1 runtime absent; use homensai-vpn-python39:night')
class LanesListLimit(unittest.TestCase):
    def test_longest_valid_values_are_read_back(self):
        ids=[str(100000000+i) for i in range(8)]
        auto=' '.join(ids);character=' '.join(i+':stable' for i in ids)
        self.assertEqual(len(character),8*(9+1+6)+7,'the longest value the writers accept')
        self.assertGreater(len(character),120)
        settings=read(auto,character)
        self.assertEqual((settings['lanes_auto'],settings['lanes_character']),(auto,character))

    def test_short_values_and_garbage_unchanged(self):
        settings=read('6010 6020','6010:stable 6020:fast')
        self.assertEqual((settings['lanes_auto'],settings['lanes_character']),('6010 6020','6010:stable 6020:fast'))
        self.assertEqual(read('x1','6010:slow')['lanes_auto'],'')
        self.assertEqual(read('1 2 3 4 5 6 7 8 9','6010')['lanes_character'],'')
        self.assertEqual(read('1 '*100,'1:stable '*20)['lanes_character'],'','beyond the writers\' limit still refused')


if __name__=='__main__':
    unittest.main()
