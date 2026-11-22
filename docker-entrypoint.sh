#!/bin/bash
set -e

python3 database/setup.py setup
python3 database/setup.py sync
exec python3 app.py
