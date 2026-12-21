#!/bin/bash
# Plants a made-up usage reading for this run (see ../fixtures/seed.py).
exec python3 "$(cd "$(dirname "$0")/.." && pwd)/fixtures/seed.py" 98 60 45
