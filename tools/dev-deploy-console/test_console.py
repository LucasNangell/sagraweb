import io
import importlib.util
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('deploy_console', Path(__file__).with_name('server.py'))
console = importlib.util.module_from_spec(spec)
spec.loader.exec_module(console)


class ConsoleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = type('Server', (), {'server_port': 43210})()

    def request(self, method, path, data=None, **headers):
        handler = console.Handler.__new__(console.Handler)
        handler.server = self.server
        handler.path = path
        body = json.dumps(data).encode() if data is not None else b''
        handler.headers = {'Host': '127.0.0.1:43210', 'Content-Length': str(len(body)), **headers}
        handler.rfile = io.BytesIO(body)
        result = []
        handler.response = lambda status, content, *args: result.append((status, content))
        getattr(handler, 'do_' + method)()
        return result[0]

    def setUp(self):
        with console.lock:
            console.state.update(running=False, kind=None, lines=[], exit_code=None)

    def test_rejects_wrong_host_token_and_origin(self):
        self.assertEqual(self.request('GET', '/', Host='example.com')[0], 403)
        self.assertEqual(self.request('GET', '/api/status')[0], 403)
        self.assertEqual(self.request('GET', '/api/status', **{'X-Sagra-Token': console.TOKEN, 'Origin': 'http://evil.example'})[0], 403)
        self.assertEqual(self.request('GET', '/api/status', **{'X-Sagra-Token': console.TOKEN})[0], 200)

    def test_validates_services_and_prevents_overlapping_operations(self):
        headers = {'X-Sagra-Token': console.TOKEN, 'Content-Type': 'application/json'}
        invalid = {'kind':'publish', 'services':['sync;bad'], 'republish':False, 'user':'', 'password':''}
        self.assertEqual(self.request('POST', '/api/start', invalid, **headers)[0], 400)
        with console.lock:
            console.state['running'] = True
        valid = {'kind':'publish', 'services':[], 'republish':False, 'user':'', 'password':''}
        self.assertEqual(self.request('POST', '/api/start', valid, **headers)[0], 409)

    def test_deploy_does_not_compile_by_default(self):
        class FakeProcess:
            stdin = type('Input', (), {'close': lambda self: None})()
            stdout = io.BytesIO(b'feito\n')
            def wait(self): return 0
        with patch.object(console.subprocess, 'Popen', return_value=FakeProcess()) as popen:
            console.run_job('deploy', {'worker':False, 'folder':False})
        command = popen.call_args.args[0]
        self.assertNotIn('-BuildWorker', command)
        self.assertNotIn('-BuildFolderOpener', command)
        self.assertEqual(console.state['exit_code'], 0)

    def test_publish_passes_only_selected_services_and_uses_stdin_for_secret(self):
        class Input:
            def write(self, value): self.value = value
            def close(self): pass
        class FakeProcess:
            stdin = Input()
            stdout = io.BytesIO(b'publicando\n')
            def wait(self): return 0
        process = FakeProcess()
        with patch.object(console.shutil, 'copyfile'), patch.object(console.Path, 'unlink'), patch.object(console.subprocess, 'Popen', return_value=process) as popen:
            console.run_job('publish', {'services':['sync'], 'republish':True, 'user':'DOM\\user', 'password':'secret'})
        command = popen.call_args.args[0]
        self.assertEqual(command[command.index('-RestartServices') + 1], 'sync')
        self.assertIn('-RepublishActive', command)
        self.assertNotIn('-Force', command)
        self.assertNotIn('secret', ' '.join(command))
        self.assertEqual(json.loads(process.stdin.value)['password'], 'secret')

    def test_api_is_accepted_as_an_independent_service(self):
        headers = {'X-Sagra-Token': console.TOKEN, 'Content-Type': 'application/json'}
        data = {'kind':'publish', 'services':['api'], 'republish':False, 'user':'', 'password':''}
        with patch.object(console.threading.Thread, 'start'):
            self.assertEqual(self.request('POST', '/api/start', data, **headers)[0], 202)

    @unittest.skipUnless(os.name == 'nt', 'PowerShell Windows necessario')
    def test_publisher_requires_all_services_for_new_release_and_allows_selective_restart_of_active_release(self):
        with tempfile.TemporaryDirectory(dir=console.HERE) as tmp:
            root = Path(tmp)
            scripts = root / 'deploy' / 'scripts'
            release = root / 'releases' / 'r2'
            shared = root / 'shared' / 'config'
            scripts.mkdir(parents=True)
            release.mkdir(parents=True)
            shared.mkdir(parents=True)
            for name in ('.env', 'config.json', 'vapid.json'):
                (shared / name).write_text('fixture')
            for name in ('check_tiff_runtime.py', 'check_release_runtime.py'):
                (release / name).write_text('fixture')
            publisher = scripts / 'publicar-release-prod.ps1'
            shutil.copyfile(console.ROOT / 'deploy/scripts/publicar-release-prod.ps1', publisher)
            (scripts / 'finish-release-junctions.ps1').write_text('$global:LASTEXITCODE=0')
            python_stub = root / 'python-stub.cmd'
            python_stub.write_text('@exit /b 0\n')
            common = r'''
Set-StrictMode -Version Latest
$script:checked = $false
function Write-DeployStep($x) { }
function Write-DeployWarn($x) { Write-Host $x }
function Write-DeployOk($x) { }
function Write-DeployErr($x) { Write-Host $x }
function Resolve-DeployProdPath($ProdPath) { return $ProdPath }
function Assert-SafeReleaseName($ReleaseName) { }
function Get-ReleaseLayoutPaths($p) { return @{ Releases=(Join-Path $p 'releases'); Shared=(Join-Path $p 'shared') } }
function Get-SagraApiPort($ProdPath) { return 8050 }
function Get-ActiveReleaseName($p) { return $env:ACTIVE_RELEASE }
function Assert-PublishReleasePolicy($ProdPath, $ReleaseName) { }
function Assert-ReleaseRehearsal($ReleasePath, $ActiveRelease, $ReleaseName) { }
function Test-IsDeployAdmin { return $true }
function Assert-SagraApiServiceForPublish { return $true }
function Resolve-SagraApiPythonExe { return $env:PYTHON_STUB }
function Enter-SystemWatchdogMaintenance { }
function Exit-SystemWatchdogMaintenance { }
function Test-SagraPortListening { return $true }
function Stop-SagraApiForDeploy { Add-Content $env:TRACE_FILE stop }
function Start-SagraApiForDeploy { Add-Content $env:TRACE_FILE start }
function Update-CurrentPointer { Add-Content $env:TRACE_FILE activate }
function Connect-ReleaseToShared { }
function Repair-DeployConfigBom { }
function Wait-SagraHealthCheck { Add-Content $env:TRACE_FILE health; return @{Ok=$true;Body='ok';Release='r2';ProcessUser='test';Mdb='ok'} }
function Get-Service { return $null }
function Get-SagraApiService { return $null }
function Write-DeployLog { }
'''
            (scripts / 'deploy-common.ps1').write_text(common)
            trace = root / 'trace.txt'
            env = {**os.environ, 'TRACE_FILE': str(trace), 'PYTHON_STUB': str(python_stub)}
            scenarios = [
                ('r1', 'api', None),
                ('r2', 'none', ['activate']),
                ('r2', 'api', ['stop', 'activate', 'start', 'health']),
            ]
            for active, services, expected in scenarios:
                with self.subTest(active=active, services=services):
                    trace.unlink(missing_ok=True)
                    # Ao parar a API, a segunda leitura da porta deve indicar que esta livre.
                    fixture = common if services == 'none' else common.replace(
                        'function Test-SagraPortListening { return $true }',
                        'function Test-SagraPortListening { if (!$script:checked) { $script:checked=$true; return $true }; return $false }')
                    (scripts / 'deploy-common.ps1').write_text(fixture)
                    result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-File', str(publisher),
                                             '-ProdPath', str(root), '-ReleaseName', 'r2', '-ConfirmProductionSwitch',
                                             '-RestartServices', services], env={**env, 'ACTIVE_RELEASE': active},
                                            capture_output=True, text=True,
                                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
                    if expected is None:
                        self.assertNotEqual(result.returncode, 0)
                        self.assertIn('exige reiniciar todos os servicos', result.stderr)
                        self.assertFalse(trace.exists())
                        continue
                    self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
                    self.assertEqual(trace.read_text().splitlines(), expected)


if __name__ == '__main__':
    unittest.main()
