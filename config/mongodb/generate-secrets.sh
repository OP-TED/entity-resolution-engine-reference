#!/bin/bash
# Generate MongoDB keyfile and mongot password file for local development.
# Run this once before first `docker compose --profile mongodb up`.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# Keyfile for replica set internal auth
if [ ! -f "$SCRIPT_DIR/keyfile" ]; then
    openssl rand -base64 756 > "$SCRIPT_DIR/keyfile"
    chmod 600 "$SCRIPT_DIR/keyfile"
    echo "Created keyfile"
else
    echo "keyfile already exists"
fi

# Password file for mongot → mongod authentication
if [ ! -f "$SCRIPT_DIR/mongot-passwordFile" ]; then
    printf 'mongotPassword' > "$SCRIPT_DIR/mongot-passwordFile"
    chmod 600 "$SCRIPT_DIR/mongot-passwordFile"
    echo "Created mongot-passwordFile"
else
    echo "mongot-passwordFile already exists"
fi

echo "Done. You can now start the MongoDB profile."
