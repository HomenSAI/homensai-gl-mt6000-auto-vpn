"""native_switch.disable_acceleration after F-44 (08.11.2026): the Python reference of lua/backend.lua's
disable_acceleration (tests/lua/test_backend_prepare_rst.lua is the Lua side with the same scenarios): every check reads
the kernel fresh (the per-process 60 s ACCELERATION_CACHE would still show an unloaded module), a failed required step is
ACCELERATION-PREPARE-STEP-FAILED and one over its bound ACCELERATION-PREPARE-TIMEOUT, the record names the step, optional
stock service steps are judged by the kernel state, at most 3 attempts per request."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[0]/'files/usr/lib/homensai-vpn'));sys.path.insert(0,str(HERE))
import native_switch as native
from test_native_switch import Backend

REQUEST='off-'+'a'*32


class Kernel:
    """Loaded modules + a backend.acceleration() that caches exactly like Linux.acceleration (ACCELERATION_CACHE)."""
    def __init__(self,loaded):
        self.loaded=list(loaded)
    def read(self):
        cached=native.ACCELERATION_CACHE.get('value')
        if cached is not None:return copy.deepcopy(cached)
        value={'loaded':list(self.loaded),'hnat_runtime':'unknown'}
        native.ACCELERATION_CACHE.update(value=copy.deepcopy(value),time=0)
        return value


class Prepare(unittest.TestCase):
    def setUp(self):
        native.ACCELERATION_CACHE.clear();self.addCleanup(native.ACCELERATION_CACHE.clear)
        self.dir=tempfile.TemporaryDirectory();self.addCleanup(self.dir.cleanup)
        patcher=patch.object(native,'PREPARE',Path(self.dir.name)/'acceleration-prepare.json');patcher.start();self.addCleanup(patcher.stop)
        exists=Path.exists
        def fake_exists(p):
            if str(p).startswith('/sys/kernel/debug/'):return False
            return str(p) in self.services or exists(p)
        patcher=patch.object(Path,'exists',fake_exists);patcher.start();self.addCleanup(patcher.stop)
        self.services=set()

    def backend(self,loaded,hnat_enable='0'):
        b=Backend();b.data['hnat_enable']=hnat_enable;b.data['firewall_defaults'][0]['.name']='defaults'
        kernel=Kernel(loaded);b.acceleration=kernel.read
        return b,kernel

    def record(self):return json.loads(native.PREPARE.read_text(encoding='utf-8'))

    def test_every_check_reads_the_kernel_fresh(self):
        b,kernel=self.backend(['mtkhnat','shortcut_fe']);self.services={'/etc/init.d/mtkhnat'}
        def cmd(args,**k):
            if args[0]=='rmmod':kernel.loaded.remove(args[1])
            return b''
        with patch.object(native,'command',side_effect=cmd) as call:
            result=native.disable_acceleration(b,REQUEST)
        self.assertEqual(result['phase'],'DONE');self.assertEqual(result['after']['loaded'],[])
        commands=[c.args[0] for c in call.call_args_list]
        self.assertIn(['rmmod','shortcut_fe'],commands);self.assertIn(['/etc/init.d/mtkhnat','stop'],commands);self.assertIn(['rmmod','mtkhnat'],commands)
        self.assertEqual(self.record()['step'],'unload-unused-mtkhnat')

    def test_a_failed_required_step_and_a_timeout_have_their_own_codes(self):
        b,_=self.backend([],hnat_enable='1')
        def fail(args,**k):
            if args[:2]==['uci','set']:raise subprocess.CalledProcessError(1,args)
            return b''
        with patch.object(native,'command',side_effect=fail):
            with self.assertRaises(native.Refused) as got:native.disable_acceleration(b,REQUEST)
        self.assertEqual(str(got.exception),'ACCELERATION-PREPARE-STEP-FAILED')
        r=self.record();self.assertEqual((r['phase'],r['step'],r['attempts']),('STARTED','vendor-config',1))
        native.PREPARE.unlink();native.ACCELERATION_CACHE.clear()
        b,_=self.backend(['shortcut_fe'])
        def slow(args,**k):
            if args[0]=='rmmod':raise subprocess.TimeoutExpired(args,5)
            return b''
        with patch.object(native,'command',side_effect=slow):
            with self.assertRaises(native.Refused) as got:native.disable_acceleration(b,REQUEST)
        self.assertEqual(str(got.exception),'ACCELERATION-PREPARE-TIMEOUT');self.assertEqual(self.record()['step'],'unload-unused-shortcut_fe')

    def test_a_failing_optional_service_step_is_judged_by_the_kernel(self):
        b,kernel=self.backend(['shortcut_fe']);self.services={'/etc/init.d/shortcut-fe'}
        def cmd(args,**k):
            if args==['/etc/init.d/shortcut-fe','stop']:raise subprocess.CalledProcessError(1,args)
            if args[0]=='rmmod':kernel.loaded.remove(args[1])
            return b''
        with patch.object(native,'command',side_effect=cmd):
            self.assertEqual(native.disable_acceleration(b,REQUEST)['phase'],'DONE')

    def test_attempt_limit_per_request_and_a_new_request_starts_again(self):
        b,_=self.backend([])
        native.atomic_json(native.PREPARE,{'request':REQUEST,'phase':'STARTED','attempts':3})
        with patch.object(native,'command') as call:
            with self.assertRaises(native.Refused) as got:native.disable_acceleration(b,REQUEST)
            self.assertEqual(str(got.exception),'ACCELERATION-PREPARE-ATTEMPT-LIMIT');call.assert_not_called()
            self.assertEqual(native.disable_acceleration(b,'off-'+'b'*32)['attempts'],1)

    def test_non_string_and_malformed_requests(self):
        b,_=self.backend([])
        for bad in (None,5,'off-'+'A'*32,'off-'+'a'*31,'off-'+'a'*33,'xoff-'+'a'*32):
            with self.assertRaises(native.Refused,msg=repr(bad)) as got:native.disable_acceleration(b,bad)
            self.assertEqual(str(got.exception),'INVALID-ACCELERATION-REQUEST')

    def test_a_module_that_stays_is_unverified(self):
        b,_=self.backend(['shortcut_fe'])
        with patch.object(native,'command',return_value=b''):
            with self.assertRaises(native.Refused) as got:native.disable_acceleration(b,REQUEST)
        self.assertEqual(str(got.exception),'SFE-DISABLE-UNVERIFIED')

    def test_lua_twin_has_the_same_codes_and_steps(self):
        lua=(HERE.parents[0]/'files/usr/lib/homensai-vpn/lua/backend.lua').read_text(encoding='utf-8')
        for word in ('INVALID-ACCELERATION-REQUEST','ACCELERATION-PREPARE-ATTEMPT-LIMIT','ACCELERATION-PREPARE-STEP-FAILED',
                     'ACCELERATION-PREPARE-TIMEOUT','UNSAFE-FIREWALL-SECTION','UNEXPECTED-DEBUGFS-PATH','UNEXPECTED-HNAT-PATH',
                     'SFE-DISABLE-UNVERIFIED','HNAT-DISABLE-UNVERIFIED',"'vendor-config'","'stop-shortcut-fe'","'reload-mtkhnat'",
                     "'read-runtime-hook'","'stop-mtkhnat-service'","'unload-unused-'",'acceleration-prepare.json',
                     "'mtkhnat.global.enable=0'","{'fast_classifier','shortcut_fe'}","{'mtkhnat','mtk_hnat'}"):
            self.assertIn(word,lua)


if __name__=='__main__':unittest.main()
