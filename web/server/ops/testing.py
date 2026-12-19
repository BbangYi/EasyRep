import os
from pathlib import Path
import stat
import subprocess


def assert_private_file(case, path):
    if os.name != "nt":
        case.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        return

    # Read the actual Windows ACL using language-independent security identifiers.
    cacls = Path(os.environ["SystemRoot"]) / "System32" / "cacls.exe"
    result = subprocess.check_output([str(cacls), str(path.resolve()), "/s"])
    acl = result.split(b'"')[1].decode("ascii")
    entries = acl.replace(";ID;", ";;").split("(")[1:]
    case.assertCountEqual(entries, ["A;;FA;;;SY)", "A;;FA;;;BA)", "A;;FA;;;OW)"])
