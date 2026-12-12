import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
import unittest


class ServiceInstallerTests(unittest.TestCase):
    def test_working_directory_is_a_literal_absolute_path_including_spaces(self):
        with tempfile.TemporaryDirectory() as d:
            repo=Path(d)/'Repo With Spaces'
            (repo/'scripts').mkdir(parents=True)
            source=Path(__file__).parents[1]
            shutil.copyfile(source/'scripts/install_services.py',repo/'scripts/install_services.py')
            (repo/'nba_forecast').mkdir()
            for name in ('__init__.py','units.py'):
                shutil.copyfile(source/'nba_forecast'/name,repo/'nba_forecast'/name)
            (repo/'dashboard/dist').mkdir(parents=True)
            (repo/'dashboard/dist/index.html').write_text('test')
            history=repo/'history.json'
            history.write_text('[]')
            units=repo/'units'
            result=subprocess.run([sys.executable,str(repo/'scripts/install_services.py'),'--directory',str(repo/'operations'),
                                   '--history',str(history),'--unit-directory',str(units)],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            for name in ('nba-forecast.service','nba-derived.service','nba-capture.service','nba-dashboard.service'):
                settings=dict(line.split('=',1) for line in (units/name).read_text().splitlines() if '=' in line)
                self.assertEqual(settings['WorkingDirectory'],str(repo))
            self.assertIn(f'derived --directory "{repo/"operations"}"',(units/'nba-derived.service').read_text())
            self.assertIn(f'capture --directory "{repo/"operations"}"',(units/'nba-capture.service').read_text())
            self.assertIn('OnCalendar=*-*-* *:*:45',(units/'nba-capture.timer').read_text())
            self.assertIn('OnCalendar=*-*-* 00,01,08..23:00/15:00 America/Los_Angeles',(units/'nba-forecast.timer').read_text())
            self.assertEqual(sorted(p.name for p in units.iterdir()),
                             ['nba-capture.service','nba-capture.timer','nba-dashboard.service','nba-derived.service','nba-derived.timer',
                              'nba-forecast.service','nba-forecast.timer'])
