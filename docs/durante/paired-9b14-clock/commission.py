"""Prepare the frozen two-phase study worker from the native commissioning program."""
from hashlib import sha256
from textwrap import dedent, indent

PARENT_SHA = "fbc593d3cc6021d6b42c8408b048190f7f6b5bda346c1ae980c7bfdc43dd0c23"


def bootstrap(original):
    if sha256(original).hexdigest() != PARENT_SHA:
        raise ValueError("commissioning source differs")
    source = original.decode()

    def change(old, new):
        nonlocal source
        if source.count(old) != 1:
            raise ValueError(f"ambiguous bootstrap insertion at {old!r}")
        source = source.replace(old, new)

    change('"stage": "commission"', '"cpu_model": next(line.split(":", 1)[1].strip() for line in '
           'Path("/proc/cpuinfo").read_text().splitlines() if line.startswith("model name")), "stage": "commission"')
    change("            shutil.rmtree(parts)", "            managed_archive = combine('managed')\n            shutil.rmtree(parts)")
    managed = dedent("""\
        import signal
        import sys
        import importlib.util
        managed_root = root / 'managed'
        managed_root.mkdir()
        with tarfile.open(managed_archive, 'r:gz') as archive:
            for member in archive:
                relative = Path(member.name)
                if relative.is_absolute() or '..' in relative.parts or not member.isfile():
                    raise ValueError('invalid managed panel member')
                target = managed_root / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open('xb') as output:
                    shutil.copyfileobj(archive.extractfile(member), output)
                target.chmod(0o755 if member.mode & 0o111 else 0o644)
        sys.path.insert(0, str(managed_root))
        import guest
        panel = guest.Panel(managed_root)
        signal.signal(signal.SIGALRM, guest.timed_out)
        if panel.identity['cpu_model'] != 'AMD EPYC 9B14' or panel.identity['affinity'] != [cpu]:
            raise ValueError('managed guest placement differs')
        identity['managed_identity'] = panel.identity
        identity['managed_rows'] = [panel.run(k, rep) for k, rep in guest.schedule(panel.cases, 3)]
        if sorted(os.sched_getaffinity(0)) != [cpu]:
            raise ValueError('CPU affinity changed before judge handoff')
        """)
    change("            self.reply(200, identity)", indent(managed, "            ") + "            self.reply(200, identity)")
    return source.encode()
