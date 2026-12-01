import os, subprocess, sys
here = os.path.dirname(os.path.abspath(__file__))
rc = 0
for t in ("test_filters.py", "test_pipeline.py", "test_infra.py"):
    print(f"--- {t}")
    rc |= subprocess.call([sys.executable, os.path.join(here, t)])
sys.exit(rc)
