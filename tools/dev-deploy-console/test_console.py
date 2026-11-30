import io
import importlib.util
import json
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
        invalid = {'kind':'publish', 'services':['sync;bad'], 'user':'', 'password':''}
        self.assertEqual(self.request('POST', '/api/start', invalid, **headers)[0], 400)
        with console.lock:
            console.state['running'] = True
        valid = {'kind':'publish', 'services':[], 'user':'', 'password':''}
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
            console.run_job('publish', {'services':['sync'], 'user':'DOM\\user', 'password':'secret'})
        command = popen.call_args.args[0]
        self.assertEqual(command[command.index('-RestartServices') + 1], 'sync')
        self.assertNotIn('secret', ' '.join(command))
        self.assertEqual(json.loads(process.stdin.value)['password'], 'secret')


if __name__ == '__main__':
    unittest.main()
