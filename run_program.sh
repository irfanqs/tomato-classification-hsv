#!/bin/bash
# Run tomato sorter on Raspberry Pi.
cd "$(dirname "$0")" || exit 1

# Activate virtualenv if one exists.
if [ -f venv/bin/activate ]; then
    source venv/bin/activate
elif [ -f .venv/bin/activate ]; then
    source .venv/bin/activate
fi

python3 main_raspi.py "$@"
