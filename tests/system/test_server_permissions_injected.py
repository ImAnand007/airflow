import subprocess
import sys


def test_injected_permissions_do_not_import_the_production_source() -> None:
    code = """
import io
import sys
from runtime.server import Server

class Permissions:
    def status(self):
        return {'microphone': True}

server = Server(lambda **kwargs: None, [], io.StringIO(), permissions=Permissions())
server._permissions_check()
assert 'runtime.permissions' not in sys.modules
"""
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)

    assert result.returncode == 0, result.stderr
