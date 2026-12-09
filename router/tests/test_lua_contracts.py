"""Actual Lua/CJSON execution with a deliberately mocked UCI cursor."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

LUA=shutil.which('lua5.1')
LUAC=shutil.which('luac5.1')
ROOT=Path(__file__).resolve().parents[1]/'files/usr/lib/homensai-vpn'
sys.path.insert(0,str(ROOT))


@unittest.skipUnless(LUA and LUAC,'Lua 5.1 runtime absent; use homensai-vpn-python39:local')
class LuaContracts(unittest.TestCase):
    def run_setup(self,payload,failure='',testroot=None,pending=None,board=None,extra=''):
        with tempfile.TemporaryDirectory() as directory:
            output=Path(directory)/'calls.json'
            executed=Path(directory)/'executed.txt'
            delta=Path(directory)/'delta';delta.mkdir()
            if pending is not None:(delta/'homensai_vpn').write_bytes(pending)
            prelude='''
local json=require('cjson')
local calls={}
local output=OUTPUT
local failure=FAILURE
local executed=EXECUTED
os.execute=function(command) local f=assert(io.open(executed,'a'));f:write(command..'\\n');f:close();return 0 end
local function record(name,config,section,key,value)
  assert(config=='homensai_vpn','unexpected UCI config')
  calls[#calls+1]={name=name,config=config,section=section,key=key,value=value}
  local f=assert(io.open(output,'w'));f:write(json.encode(calls));f:close()
end
package.preload['uci']=function()
 local function copy(value)
  if type(value)~='table' then return value end
  local out={};for key,item in pairs(value) do out[key]=copy(item) end;return out
 end
 local committed={main={['.type']='main'},cfg_existing={['.type']='server',profile='wireguard:peer_7'}}
 local cursor_count=0
 local function cursor()
 cursor_count=cursor_count+1
 local current_cursor=cursor_count
 local staged=copy(committed)
 local c={}
 function c:get_savedir() if failure=='savedir' then return nil end;return DELTA end
 function c:set(config,section,key,value)
  record('set',config,section,key,value);if failure=='set' then return nil end
  if value==nil then staged[section]={['.type']=key}
  else staged[section]=staged[section] or {};staged[section][key]=value end
  return true
 end
 function c:get(config,section,key)
  assert(config=='homensai_vpn')
  if current_cursor>1 and failure=='readback_error' then error('PRIVATE_SENTINEL') end
  local row=staged[section];if not row then return nil end
  if key then return row[key] end;return row['.type']
 end
 function c:foreach(config,kind,callback)
  assert(config=='homensai_vpn' and kind=='server')
  for name,row in pairs(staged) do if row['.type']=='server' then local value=copy(row);value['.name']=name;callback(value) end end
 end
 function c:save(config) record('save',config);if failure=='save' then return nil end;return true end
 function c:commit(config)
  record('commit',config);if failure=='commit' then return nil end
  committed=copy(staged)
  if failure=='readback_main' then committed.main.interval='PRIVATE_SENTINEL' end
  if failure=='readback_server' then committed.cfg_existing.name='PRIVATE_SENTINEL' end
  if failure=='readback_marker' then committed.main.onboarding_complete=nil end
  return true
 end
 function c:revert(config) record('revert',config);staged=copy(committed);return true end
 function c:delete(config,section,key)
  record('delete',config,section,key);if failure=='delete' then return nil end
  if staged[section] then staged[section][key]=nil end;return true
 end
 return c
 end
 return {cursor=cursor}
end
'''.replace('EXECUTED',json.dumps(str(executed))).replace('OUTPUT',json.dumps(str(output))).replace('FAILURE',json.dumps(failure)).replace('DELTA',json.dumps(str(delta)))
            environment=dict(os.environ)
            if board is not None:
                prelude += "\nlocal original_open=io.open;io.open=function(path,mode) if path=='/tmp/sysinfo/board_name' then local f=io.tmpfile();f:write("+json.dumps(board)+");f:seek('set');return f end;return original_open(path,mode) end\n"
            prelude += extra
            if testroot is not None:environment['HOMENSAI_SETUP_TEST_ROOT']=testroot
            result=subprocess.run([LUA,'-e',prelude,str(ROOT/'setup_save.lua')],
                                  input=payload,capture_output=True,env=environment,timeout=5)
            calls=json.loads(output.read_text()) if output.exists() else []
            self.executed=executed.read_text().splitlines() if executed.exists() else []
            return result,calls

    def payload(self):
        return json.dumps(dict(main={'interval':'30'},servers=[dict(section='srv_new',
            profile='wireguard:peer_7',name='Имя пользователя',channel='Main',priority='2',enabled='1')])).encode()

    def test_config_file_is_made_root_only_after_a_commit_and_never_otherwise(self):
        telegram=json.dumps({'main':{'telegram_token':'123456789:'+'Ab3_'*9,'telegram_chat':'-1001'},'servers':[]}).encode()
        result,calls=self.run_setup(telegram,pending=b'')
        self.assertEqual(result.stdout,b'OK')
        self.assertEqual(self.executed,['chmod 0600 /etc/config/homensai_vpn','sync'])
        self.assertNotIn(b'123456789',b' '.join(c.encode() for c in self.executed),'the token never reaches a command line')
        result,calls=self.run_setup(self.payload(),pending=b'',testroot='/tmp/homensai-setup-test-abc_1')
        self.assertEqual(self.executed,['chmod 0600 /tmp/homensai-setup-test-abc_1/config/homensai_vpn','sync'])
        for failure in ('set','save','commit','delete'):
            payload=json.dumps({'main':{'interval':'30'},'servers':[],'delete':['telegram_token']}).encode()
            result,calls=self.run_setup(payload,failure=failure,pending=b'')
            self.assertNotEqual(result.returncode,0,failure)
            self.assertEqual(self.executed,[],failure+': nothing is changed when the write fails')
        result,calls=self.run_setup(self.payload(),pending=b"homensai_vpn.main.interval='99'\n")
        self.assertEqual(self.executed,[],'a refused request touches nothing')

    def test_saved_setting_survives_a_power_cut_the_config_directory_is_flushed_before_ok(self):
        """S-01 (settings audit 16.11.2026): libuci commit = temporary file + fsync + rename, but the rename itself is not
        flushed: on UBIFS it can stay in the write buffer for seconds, and a power cut right after the page said "Saved"
        brings the old /etc/config/homensai_vpn back. The directory is flushed (durable.lua step 5) before OK."""
        result,calls=self.run_setup(self.payload(),pending=b'')
        self.assertEqual(result.stdout,b'OK')
        self.assertEqual(self.executed,['chmod 0600 /etc/config/homensai_vpn','sync'],'without nixio: one sync after the commit')
        nixio=r'''
package.preload['nixio']=function() return {open=function(path,mode)
  local f=assert(io.open(executed,'a'));f:write('nixio-open '..path..' '..mode..'\n');f:close()
  return {sync=function() local g=assert(io.open(executed,'a'));g:write('nixio-sync '..path..'\n');g:close();return true end,
          close=function() return true end}
end} end
'''
        result,calls=self.run_setup(self.payload(),pending=b'',extra=nixio)
        self.assertEqual(result.stdout,b'OK')
        self.assertEqual(self.executed,['chmod 0600 /etc/config/homensai_vpn','nixio-open /etc/config r','nixio-sync /etc/config'],
                         'with nixio: an fsync of the config directory, no global sync')
        result,calls=self.run_setup(self.payload(),pending=b'',testroot='/tmp/homensai-setup-test-abc_2',extra=nixio)
        self.assertEqual(self.executed[1:],['nixio-open /tmp/homensai-setup-test-abc_2/config r','nixio-sync /tmp/homensai-setup-test-abc_2/config'])
        failing=r'''
os.execute=function(command) local f=assert(io.open(executed,'a'));f:write(command..'\n');f:close();if command=='sync' then return 1 end;return 0 end
'''
        result,calls=self.run_setup(self.payload(),pending=b'',extra=failing)
        self.assertNotEqual(result.returncode,0)
        self.assertEqual(result.stdout,b'SETUP-SAVE-UNCONFIRMED','committed but not proven on flash: never a plain OK')
        for failure in ('set','save','commit'):
            result,calls=self.run_setup(self.payload(),failure=failure,pending=b'')
            self.assertNotIn('sync',self.executed,failure+': nothing to flush when nothing was committed')

    def test_model_is_verified_before_any_uci_change(self):
        for board, selected, expected in (
                ('glinet,mt3000-snand\n', 'mt3000', True),
                ('glinet,gl-mt6000\n', 'mt6000', True),
                ('glinet,mt3000-snand\n', 'mt6000', False),
                ('unknown\n', 'mt3000', False),
                ('unknown\n', 'auto', True),
                ('glinet,mt3000-snand\n', 'bad', False)):
            payload=json.dumps({'main':{'router_model':selected},'servers':[]}).encode()
            result,calls=self.run_setup(payload,board=board)
            self.assertEqual(result.returncode==0, expected, (board,selected,result.stderr))
            if not expected:
                self.assertFalse(any(call['name'] in ('set','save','commit') for call in calls))

    def test_telegram_brief_saved_explicitly_and_mixed_selection_rejected(self):
        for value in ('brief', 'none', 'servers,events'):
            result,calls=self.run_setup(json.dumps({'main':{'telegram_items':value},'servers':[]}).encode())
            self.assertEqual(result.stdout,b'OK')
            self.assertIn(('set','telegram_items',value),[(c['name'],c.get('key'),c.get('value')) for c in calls])
        for value in ('brief,servers', 'brief,brief', '', 'servers,', 'unknown'):
            result,calls=self.run_setup(json.dumps({'main':{'telegram_items':value},'servers':[]}).encode())
            self.assertNotEqual(result.returncode,0)
            self.assertFalse(any(c['name'] in ('set','save','commit') for c in calls))

    def test_telegram_what_saved_and_other_values_rejected(self):
        # a12-111 rc2: what Telegram sends - all | loss (only when the internet disappears)
        for value in ('all', 'normal', 'reliability', 'errors', 'loss'):  # a12-112: the five levels
            result,calls=self.run_setup(json.dumps({'main':{'telegram_what':value},'servers':[]}).encode())
            self.assertEqual(result.stdout,b'OK')
            self.assertIn(('set','telegram_what',value),[(c['name'],c.get('key'),c.get('value')) for c in calls])
        for value in ('', 'Loss', 'none', 'loss,all', 'Errors', 'brief'):
            result,calls=self.run_setup(json.dumps({'main':{'telegram_what':value},'servers':[]}).encode())
            self.assertNotEqual(result.returncode,0)
            self.assertFalse(any(c['name'] in ('set','save','commit') for c in calls))

    def test_pending_delta_refuses_without_writes_or_revert(self):
        for pending in (b"homensai_vpn.main.interval='99'\n",b'\x00'):
            result,calls=self.run_setup(self.payload(),pending=pending)
            self.assertNotEqual(result.returncode,0)
            self.assertEqual(result.stdout,b'SETUP-PENDING-DELTA')
            self.assertEqual(calls,[])

    def test_unknown_savedir_fails_closed_and_empty_delta_is_allowed(self):
        result,calls=self.run_setup(self.payload(),failure='savedir')
        self.assertNotEqual(result.returncode,0)
        self.assertEqual(result.stdout,b'SETUP-DELTA-UNVERIFIED')
        self.assertEqual(calls,[])
        result,calls=self.run_setup(self.payload(),pending=b'')
        self.assertEqual(result.returncode,0)
        self.assertEqual(result.stdout,b'OK')

    def test_only_the_telegram_token_can_be_deleted_and_failure_reverts(self):
        ok=json.dumps({'main':{'telegram_enabled':'0'},'servers':[],'delete':['telegram_token']}).encode()
        result,calls=self.run_setup(ok,pending=b'')
        self.assertEqual(result.stdout,b'OK')
        self.assertIn(('delete','main','telegram_token'),[(c['name'],c.get('section'),c.get('key')) for c in calls])
        for key in ('telegram_chat','enabled','interval','../x'):
            bad=json.dumps({'main':{},'servers':[],'delete':[key]}).encode()
            result,calls=self.run_setup(bad,pending=b'')
            self.assertNotEqual(result.returncode,0)
            self.assertNotIn('delete',[c['name'] for c in calls]);self.assertIn('revert',[c['name'] for c in calls])
        result,calls=self.run_setup(ok,failure='delete',pending=b'')
        self.assertNotEqual(result.returncode,0);self.assertIn('revert',[c['name'] for c in calls]);self.assertNotIn('commit',[c['name'] for c in calls])

    def test_fast_switch_option_is_writable_as_a_string_only(self):
        result,calls=self.run_setup(json.dumps({'main':{'fast_switch':'0'},'servers':[]}).encode(),pending=b'')
        self.assertEqual(result.stdout,b'OK');self.assertEqual({c['key'] for c in calls if c['name']=='set'},{'fast_switch'})
        result,calls=self.run_setup(json.dumps({'main':{'fast_switch':False},'servers':[]}).encode(),pending=b'')
        self.assertNotEqual(result.returncode,0)

    def test_every_recovery_field_the_payload_accepts_reaches_the_config(self):
        # review 04.11.2026 (finding 7): recovery_settings.payload took the flap fields, this writer refused them (SETUP-SAVE-FAILED)
        import recovery_settings as recovery
        values=dict(recovery.DEFAULTS,interval=30,failure_model='hmm',flap_model='halflife',flap_limit=4,flap_window=30,
                    flap_halflife=1200,flap_suppress=2000,flap_reuse=400)
        data=recovery.payload(values)
        self.assertTrue({'recovery_'+key for key in recovery.FLAP_FIELDS}<=set(data['main']))
        result,calls=self.run_setup(json.dumps(data).encode(),pending=b'')
        self.assertEqual(result.stdout,b'OK',result)
        self.assertEqual({c['key'] for c in calls if c['name']=='set'},set(data['main']))

    def test_terms_keys_are_writable_and_arbitrary_keys_are_not(self):
        result,calls=self.run_setup(json.dumps({'main':{'terms_version':'1','terms_time':'1792000000'},'servers':[]}).encode(),pending=b'')
        self.assertEqual(result.stdout,b'OK');self.assertEqual({c['key'] for c in calls if c['name']=='set'},{'terms_version','terms_time'})
        result,calls=self.run_setup(json.dumps({'main':{'terms_accepted_by':'x'},'servers':[]}).encode(),pending=b'')
        self.assertNotEqual(result.returncode,0)

    def test_auto_policy_and_interval_are_saved_in_one_scoped_commit(self):
        data={'main':{'interval':'20','recovery_failures':'4','recovery_attempt_limit':'5',
                      'recovery_attempt_window':'8'},'servers':[]}
        result,calls=self.run_setup(json.dumps(data).encode(),pending=b'')
        self.assertEqual(result.returncode,0);self.assertEqual(result.stdout,b'OK')
        self.assertEqual({c['key']for c in calls if c['name']=='set'},set(data['main']))
        self.assertEqual([c['name']for c in calls].count('commit'),1)

    def test_onboarding_marker_and_all_preferences_use_exactly_one_commit(self):
        payload=json.loads(self.payload())
        payload['main'].update(onboarding_version='1',onboarding_complete='1',onboarding_pair_deferred='1')
        result,calls=self.run_setup(json.dumps(payload).encode(),pending=b'')
        self.assertEqual(result.returncode,0);self.assertEqual(result.stdout,b'OK')
        self.assertEqual([row['name'] for row in calls].count('commit'),1)
        marker_positions=[index for index,row in enumerate(calls) if row.get('key') in
                          ('onboarding_version','onboarding_complete','onboarding_pair_deferred')]
        self.assertEqual(len(marker_positions),3)
        self.assertLess(max(marker_positions),next(index for index,row in enumerate(calls) if row['name']=='commit'))

    def test_fresh_committed_cursor_must_confirm_main_server_and_marker(self):
        payload=json.loads(self.payload())
        payload['main'].update(onboarding_version='1',onboarding_complete='1',onboarding_pair_deferred='1')
        for failure in ('readback_main','readback_server','readback_marker','readback_error'):
            with self.subTest(failure=failure):
                result,calls=self.run_setup(json.dumps(payload).encode(),failure=failure,pending=b'')
                self.assertNotEqual(result.returncode,0)
                self.assertEqual(result.stdout,b'SETUP-SAVE-UNCONFIRMED')
                self.assertNotIn(b'PRIVATE_SENTINEL',result.stdout)
                self.assertEqual([row['name'] for row in calls].count('commit'),1)

    def test_all_packaged_lua_parses(self):
        for path in ROOT.glob('*.lua'):
            with self.subTest(file=path.name):
                result=subprocess.run([LUAC,'-p',str(path)],capture_output=True,timeout=5)
                self.assertEqual(result.returncode,0,result.stderr.decode())

    def test_existing_section_identity_and_unicode_are_preserved(self):
        result,calls=self.run_setup(self.payload())
        self.assertEqual(result.returncode,0)
        self.assertEqual(result.stdout,b'OK')
        server=[row for row in calls if row.get('key')=='name'][0]
        self.assertEqual(server['section'],'cfg_existing')
        self.assertEqual(server['value'],'Имя пользователя')
        self.assertEqual(calls[-1]['name'],'commit')
        self.assertFalse(any(row.get('section')=='srv_new' for row in calls))

    def test_unknown_fields_and_malformed_json_revert_without_commit(self):
        for payload in (b'{broken',b'{"main":{"network":"bad"},"servers":[]}',
                        b'{"main":null,"servers":[]}',b'{"main":{"interval":30},"servers":[]}'):
            with self.subTest(payload=payload):
                result,calls=self.run_setup(payload)
                self.assertNotEqual(result.returncode,0)
                self.assertFalse(any(row['name']=='commit' for row in calls))
                self.assertEqual(calls[-1]['name'],'revert')

    def test_set_save_commit_failures_are_reported_and_reverted(self):
        for failure in ('set','save','commit'):
            result,calls=self.run_setup(self.payload(),failure)
            self.assertNotEqual(result.returncode,0)
            self.assertNotIn(b'OK',result.stdout)
            self.assertEqual(calls[-1]['name'],'revert')
            self.assertTrue(all(row['config']=='homensai_vpn' for row in calls))

    def test_size_and_test_root_reject_before_uci_writes(self):
        for payload,testroot in ((b'x'*65537,None),(self.payload(),'/tmp/unapproved-root')):
            result,calls=self.run_setup(payload,testroot=testroot)
            self.assertNotEqual(result.returncode,0)
            self.assertEqual(calls,[])


if __name__=='__main__':unittest.main()
