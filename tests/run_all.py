"""Run every test file. Exit code 1 if any check fails."""
import subprocess, sys, pathlib
here = pathlib.Path(__file__).parent
bad = 0
for t in sorted(here.glob("test_*.py")):
    r = subprocess.run([sys.executable, str(t), *sys.argv[1:]], capture_output=True, text=True, cwd=here)
    out = r.stdout + r.stderr
    fails = [l for l in out.splitlines() if l.startswith("FAIL") or "Traceback" in l or "Error" in l]
    print(f"{t.name}: {out.count(chr(10) + 'PASS') + out.startswith('PASS')} pass, {len(fails)} fail")
    for l in fails[:8]: print("   ", l)
    bad += bool(fails) or r.returncode not in (0,)
sys.exit(1 if bad else 0)
