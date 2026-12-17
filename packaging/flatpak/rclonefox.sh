#!/bin/sh
# -P: never import Python files from the folder the command is run in
PYTHONPATH="/app/share/rclonefox${PYTHONPATH:+:$PYTHONPATH}" exec python3 -P -m rclonefox "$@"
