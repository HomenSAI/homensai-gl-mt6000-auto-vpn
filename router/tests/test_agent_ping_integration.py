"""Optional Ping infrastructure failures must not change monitor health or Auto data."""
from contextlib import ExitStack
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'files/usr/lib/homensai-vpn'))
import agent
import icmp_ping


class PingIntegrationTests(unittest.TestCase):
    def test_failed_optional_sampler_does_not_fail_the_monitor_pass(self):
        profile=dict(id='wireguard:peer_1',section='peer_1',name='Example',protocol='wireguard',interface='wgclient1',
                     administrative_state='enabled',vendor_tunnel_id='wireguard:wgclient1')
        data={'profiles':[profile],'servers':[],'wan_interfaces':[],
              'settings':{'interval':30,'checkpoint':900,'probe_limit':2,'plan_enabled':False}}
        measured=dict(id=profile['id'],time=time.time(),device='wgclient1',mark=4096,table='1001',ifindex=7,
                      code=None,dns_ok=True,https_success=3,rtt_ms=25,administrative_state='enabled')
        with tempfile.TemporaryDirectory()as directory,ExitStack()as stack:
            root=Path(directory)
            for name,value in [('RUNTIME',root),('PERSIST',root),('STOP',False)]:stack.enter_context(patch.object(agent,name,value))
            stack.enter_context(patch('auto_control.RUNTIME',root));stack.enter_context(patch('auto_control.PERSIST',root))
            # trace ring RAM dir per test (a12-33): test_agent leaves /tmp/homensai-vpn-trace in a CI lane; at start the monitor then
            # dumps that 'survived' ring via logger, and subprocess waits with time.sleep (patched here to end the pass) -> STOP before
            # the first pass, only when logger is slow (Linux omarchy under full load, CI a1233-00cd3e4a/2a5a34c1/b8b72b05)
            stack.enter_context(patch('trace_ring.RAM_DIR',str(Path(root)/'trace-ram')))
            stack.enter_context(patch.object(agent,'inventory',return_value=data))
            stack.enter_context(patch('website_response.WebsiteSampler'))
            stack.enter_context(patch.object(agent,'probe',return_value=measured))
            stack.enter_context(patch.object(agent,'restore',return_value=(agent.Accounting(),None)))
            stack.enter_context(patch.object(agent,'sample_counters'));stack.enter_context(patch.object(agent,'sample_wan_counters',return_value=[]))
            stack.enter_context(patch.object(agent,'checkpoint'))
            stack.enter_context(patch('telegram_report.deliver',return_value=({'enabled':False},{},False)))
            stack.enter_context(patch('system_readiness.snapshot',return_value={}))
            # The boot-resume worker (boot_resume.start_thread, owner decision 31.10.2026) is a daemon thread with its own tests
            # (test_boot_resume). Here time.sleep is patched process-wide to end the pass, so that thread's first sleep would set
            # STOP before the first monitor pass and serve() would return without measuring (the 4 failures seen since 9fa3c58e).
            stack.enter_context(patch('boot_resume.start_thread'))
            stack.enter_context(patch('server_pick.job'))  # the round thread writes into RUNTIME: never races the cleanup
            stack.enter_context(patch('speed_test.observe_traffic'));stack.enter_context(patch('speed_test.automatic_new',return_value=set()))
            stack.enter_context(patch('speed_test.active_job',return_value=False));stack.enter_context(patch('speed_test.cancel'))
            sampler=stack.enter_context(patch.object(icmp_ping,'PingSampler')).return_value
            sampler.apply.side_effect=OSError('PRIVATE_SENTINEL')
            # time.sleep is patched process-wide: only the monitor (serve runs monitor_loop in the MAIN thread) may end the pass.
            # A sleep of any helper thread (status server, advisor, ...) setting STOP first ended serve() before the first pass:
            # 'apply called 0 times', seen once on Linux omarchy under full load (CI a1233-00cd3e4a, 15.11.2026; 0/30 on repeat).
            def finish(_):
                if threading.current_thread() is threading.main_thread():agent.STOP=True
            stack.enter_context(patch.object(agent.time,'sleep',side_effect=finish))
            agent.serve();sampler.apply.assert_called_once();sampler.close.assert_called_once()
            status=agent.read_json(root/'status.json')
            self.assertNotIn('error',status);row=status['profiles'][0]
            self.assertIsNone(row['code']);self.assertTrue(row['dns_ok']);self.assertEqual(row['https_success'],3);self.assertEqual(row['rtt_ms'],25)
            self.assertEqual(row['ping']['code'],'PING-UNAVAILABLE');self.assertIsNone(row['ping']['rtt_ms'])
            self.assertNotIn('PRIVATE',str(status))


if __name__=='__main__':unittest.main()
