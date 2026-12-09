from contextlib import ExitStack
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'files/usr/lib/homensai-vpn'))
import agent
import speed_test
import telegram_report


class AgentIntegrationTests(unittest.TestCase):
    def test_main_monitor_feeds_wan_traffic_to_optional_speed_guard(self):
        with tempfile.TemporaryDirectory() as directory,ExitStack() as stack:
            path=Path(directory);data={'profiles':[{'id':'wireguard:peer_1','name':'Example','interface':'wgclient1','protocol':'wireguard','vendor_tunnel_id':'wireguard:wgclient1'}],
                'servers':[],'wan_interfaces':['wan'],'settings':{'interval':30,'checkpoint':900,'probe_limit':16,'plan_enabled':False}}
            for name,value in [('RUNTIME',path),('PERSIST',path),('STOP',False)]:stack.enter_context(patch.object(agent,name,value))
            stack.enter_context(patch('auto_control.RUNTIME',path))
            # trace ring RAM dir per test (a12-33): test_agent leaves /tmp/homensai-vpn-trace in a CI lane; at start the monitor then
            # dumps that 'survived' ring via logger, and subprocess waits with time.sleep (patched here to end the pass) -> STOP before
            # the first pass, only when logger is slow (Linux omarchy under full load, CI a1233-00cd3e4a/2a5a34c1/b8b72b05)
            stack.enter_context(patch('trace_ring.RAM_DIR',str(Path(path)/'trace-ram')))
            # time.sleep is patched process-wide below; the boot-resume daemon thread (own tests: test_boot_resume) would
            # otherwise set STOP with its first sleep before the first monitor pass (same root cause as test_agent_ping_integration).
            stack.enter_context(patch('boot_resume.start_thread'))
            stack.enter_context(patch('server_pick.job'))  # the round thread writes into RUNTIME: never races the cleanup
            stack.enter_context(patch('auto_control.PERSIST',path))
            stack.enter_context(patch.object(agent,'inventory',return_value=data))
            stack.enter_context(patch('website_response.WebsiteSampler'))
            stack.enter_context(patch.object(agent,'restore',return_value=(agent.Accounting(),None)))
            stack.enter_context(patch.object(agent,'probe',return_value={'id':'wireguard:peer_1','time':1792000000,'code':None,'device':'wgclient1','dns_ok':True,'https_success':3,'rtt_ms':30}))
            stack.enter_context(patch.object(agent,'sample_counters'))
            wan=stack.enter_context(patch.object(agent,'sample_wan_counters',return_value=[{'device':'eth1'}]))
            stack.enter_context(patch.object(agent,'checkpoint'))
            stack.enter_context(patch.object(telegram_report,'deliver',return_value=({'enabled':False},{},False)))
            observe=stack.enter_context(patch.object(speed_test,'observe_traffic'))
            stack.enter_context(patch.object(speed_test,'automatic_new',return_value={'wireguard:peer_1'}))
            stack.enter_context(patch.object(speed_test,'active_job',return_value=False))
            stack.enter_context(patch.object(speed_test,'cancel'))
            # only the monitor (main thread) ends the pass: a helper thread's sleep must not set STOP first (CI a1233-2a5a34c1,
            # Linux omarchy under full load: 'sample_wan_counters called 0 times'; same race as test_agent_ping_integration)
            def stop(_):
                if threading.current_thread() is threading.main_thread():agent.STOP=True
            stack.enter_context(patch.object(agent.time,'sleep',side_effect=stop))
            agent.serve()
            wan.assert_called_once()
            observe.assert_called_once_with([{'device':'eth1'}],scope='wan')
            state=agent.read_json(path/'status.json')
            self.assertFalse(any(e.get('code')=='SPEED-MONITOR-UNAVAILABLE' for e in state['events']))


if __name__=='__main__':unittest.main()
