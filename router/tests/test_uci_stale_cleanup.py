"""a12-40 X5: boot-time removal of stale /etc/config/.homensai_vpn.uci-* temp files (init script uci_stale_cleanup)."""
import os,re,subprocess,tempfile,unittest
from pathlib import Path

INIT=Path(__file__).resolve().parents[1]/'files'/'etc'/'init.d'/'homensai-vpn'


def function():
    text=INIT.read_text(encoding='utf-8')
    match=re.search(r'^uci_stale_cleanup\(\) \{\n.*?^\}\n',text,re.S|re.M)
    assert match
    return match.group(0)


class UciStaleCleanup(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();root=Path(self.tmp.name)
        self.cfg=root/'config';self.cfg.mkdir();self.mark=root/'run'/'mark'
        self.up=root/'uptime';self.up.write_text('120.55 400.00\n')
        (self.cfg/'homensai_vpn').write_text('config main main\n')
        (self.cfg/'network').write_text('x\n')
        self.addCleanup(self.tmp.cleanup)

    def run_fn(self):
        env=dict(os.environ,HV_UCI_DIR=self.cfg.as_posix(),HV_UCI_UPTIME=self.up.as_posix(),HV_UCI_MARK=self.mark.as_posix())
        script='logger() { echo "$@" >> "$HV_UCI_DIR/../log"; }\n'+function()+'uci_stale_cleanup\n'
        return subprocess.run(['sh','-c',script],env=env,capture_output=True,text=True,timeout=30)

    def names(self):return sorted(p.name for p in self.cfg.iterdir())

    def test_removes_only_exact_prefix_regular_files(self):
        for name in ('.homensai_vpn.uci-AbC123','.homensai_vpn.uci-x'):(self.cfg/name).write_text('tmp')
        (self.cfg/'.other.uci-AbC123').write_text('keep');(self.cfg/'.homensai_vpn.lock').write_text('keep')
        (self.cfg/'.homensai_vpn.uci-dir').mkdir()
        os.symlink(str(self.cfg/'network'),str(self.cfg/'.homensai_vpn.uci-link'))
        result=self.run_fn();self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(self.names(),['.homensai_vpn.lock','.homensai_vpn.uci-dir','.homensai_vpn.uci-link','.other.uci-AbC123','homensai_vpn','network'])
        self.assertIn('UCI-STALE-TEMP-CLEANED: 2',(self.cfg.parent/'log').read_text())

    def test_runs_once_per_boot(self):
        self.run_fn();(self.cfg/'.homensai_vpn.uci-late').write_text('a live commit')
        self.run_fn();self.assertIn('.homensai_vpn.uci-late',self.names())

    def test_late_start_of_a_running_system_never_deletes(self):
        self.up.write_text('86400.00 1.00\n');(self.cfg/'.homensai_vpn.uci-live').write_text('x')
        self.run_fn();self.assertIn('.homensai_vpn.uci-live',self.names())

    def test_unreadable_uptime_and_missing_dir_are_harmless(self):
        self.up.write_text('garbage');(self.cfg/'.homensai_vpn.uci-a').write_text('x')
        self.assertEqual(self.run_fn().returncode,0);self.assertIn('.homensai_vpn.uci-a',self.names())
        self.up.write_text('5.0 1\n');self.mark.unlink();self.cfg.rename(self.cfg.parent/'gone')
        self.cfg=self.cfg.parent/'gone';self.cfg.rename(self.cfg.parent/'config')
        self.cfg=self.cfg.parent/'config'

    def test_called_at_start_before_config_load(self):
        text=INIT.read_text(encoding='utf-8')
        self.assertLess(text.index('\n    uci_stale_cleanup\n'),text.index('    config_load homensai_vpn\n'))


if __name__=='__main__':unittest.main()
