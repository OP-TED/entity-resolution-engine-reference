#!/bin/bash
# ─────────────────────────────────────────────────────────────────────────────
# MongoDB Initialization Entrypoint
# ─────────────────────────────────────────────────────────────────────────────
# Waits for mongod to be ready, then initializes the replica set and users.
# Uses the MongoDB localhost exception to create the first admin user.
# Runs as a one-shot init container sharing the mongodb network namespace.
# ─────────────────────────────────────────────────────────────────────────────

set -e

MONGOD_HOST="localhost"
ADMIN_USER="${MONGODB_USER:-admin}"
ADMIN_PASS="${MONGODB_PASSWORD:-ere_dev_password}"

echo "[init] Waiting for mongod to accept connections..."
for i in $(seq 1 60); do
    if mongosh --host "$MONGOD_HOST" --port 27017 --quiet --eval "db.adminCommand('ping')" 2>/dev/null; then
        echo "[init] mongod is ready."
        break
    fi
    if [ $i -eq 60 ]; then
        echo "[init] ERROR: mongod did not start within 60 seconds"
        exit 1
    fi
    sleep 1
done

# Check if auth is already configured (i.e., this is a restart with existing data)
echo "[init] Checking if MongoDB is already initialized..."
AUTH_CHECK=$(mongosh --host "$MONGOD_HOST" --port 27017 -u "$ADMIN_USER" -p "$ADMIN_PASS" --authenticationDatabase admin --quiet --eval "
    try { var s = rs.status(); print('ALREADY_INITIALIZED'); }
    catch(e) { print('NOT_INITIALIZED'); }
" 2>/dev/null || echo "NO_AUTH")

if [ "$AUTH_CHECK" = "ALREADY_INITIALIZED" ]; then
    echo "[init] MongoDB already initialized (replica set active, auth configured). Nothing to do."
    exit 0
fi

# Step 1: Initialize replica set (localhost exception — no auth needed on fresh deploy)
echo "[init] Initializing replica set..."
mongosh --host "$MONGOD_HOST" --port 27017 --quiet --eval "
try {
    rs.initiate({ _id: 'rs0', members: [{ _id: 0, host: 'ere-mongodb:27017' }] });
    print('[init] Replica set initiated.');
} catch (e) {
    if (e.codeName === 'AlreadyInitialized') {
        print('[init] Replica set already initialized.');
    } else {
        print('[init] rs.initiate error: ' + e.message);
        throw e;
    }
}
"

# Wait for primary election
echo "[init] Waiting for primary election..."
for i in $(seq 1 30); do
    IS_PRIMARY=$(mongosh --host "$MONGOD_HOST" --port 27017 --quiet --eval "
        try { var s = rs.status(); s.members.some(m => m.stateStr === 'PRIMARY') ? 'true' : 'false' }
        catch(e) { 'false' }
    " 2>/dev/null)
    if [ "$IS_PRIMARY" = "true" ]; then
        echo "[init] Primary elected."
        break
    fi
    sleep 1
done

# Step 2: Create admin user via localhost exception (createUser works without auth for first user)
echo "[init] Creating admin user via localhost exception..."
mongosh --host "$MONGOD_HOST" --port 27017 --quiet --eval "
try {
    db.getSiblingDB('admin').createUser({
        user: '$ADMIN_USER',
        pwd: '$ADMIN_PASS',
        roles: ['root']
    });
    print('[init] Created admin user.');
} catch (e) {
    if (e.codeName === 'DuplicateKey' || e.code === 51003) {
        print('[init] Admin user already exists.');
    } else {
        print('[init] Admin user error: ' + e.message);
        throw e;
    }
}
"

# Step 3: Create mongotUser (authenticate as admin)
echo "[init] Creating mongotUser for vector search..."
mongosh --host "$MONGOD_HOST" --port 27017 -u "$ADMIN_USER" -p "$ADMIN_PASS" --authenticationDatabase admin --quiet --eval "
try {
    db.getSiblingDB('admin').createUser({
        user: 'mongotUser',
        pwd: 'mongotPassword',
        roles: ['searchCoordinator']
    });
    print('[init] Created mongotUser with searchCoordinator role.');
} catch (e) {
    if (e.codeName === 'DuplicateKey' || e.code === 51003) {
        print('[init] mongotUser already exists.');
    } else {
        print('[init] mongotUser error: ' + e.message);
        throw e;
    }
}
"

# Step 4: Create ERE application user
echo "[init] Creating ERE application user..."
mongosh --host "$MONGOD_HOST" --port 27017 -u "$ADMIN_USER" -p "$ADMIN_PASS" --authenticationDatabase admin --quiet --eval "
try {
    db.getSiblingDB('admin').createUser({
        user: 'ere',
        pwd: 'ere_dev_password',
        roles: [
            { role: 'readWrite', db: 'ere' },
            { role: 'dbAdmin', db: 'ere' }
        ]
    });
    print('[init] Created ere user.');
} catch (e) {
    if (e.codeName === 'DuplicateKey' || e.code === 51003) {
        print('[init] ere user already exists.');
    } else {
        print('[init] ere user error: ' + e.message);
        throw e;
    }
}
"

echo "[init] MongoDB initialization complete."
