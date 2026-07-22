// ─────────────────────────────────────────────────────────────────────────────
// MongoDB Replica Set & mongot User Initialization
// ─────────────────────────────────────────────────────────────────────────────
// This script runs once after mongod starts to:
//   1. Initiate the single-node replica set (required for mongot change streams)
//   2. Wait for the replica set to elect a primary
//   3. Create the mongotUser with the searchCoordinator role
//   4. Create the ere application user for the ERE prototype
//
// Usage (from docker exec or entrypoint):
//   mongosh -u admin -p <password> --authenticationDatabase admin < init-replica-set.js
// ─────────────────────────────────────────────────────────────────────────────

// Step 1: Initiate replica set (idempotent — skips if already initialized)
try {
    const status = rs.status();
    print("Replica set already initialized: " + status.set);
} catch (e) {
    print("Initiating replica set rs0...");
    rs.initiate({
        _id: "rs0",
        members: [{ _id: 0, host: "ere-mongodb:27017" }]
    });
    print("Replica set initiated.");
}

// Step 2: Wait for primary election
print("Waiting for primary election...");
let attempts = 0;
while (attempts < 30) {
    const status = rs.status();
    const primary = status.members && status.members.find(m => m.stateStr === "PRIMARY");
    if (primary) {
        print("Primary elected: " + primary.name);
        break;
    }
    sleep(1000);
    attempts++;
}

if (attempts >= 30) {
    print("ERROR: Primary not elected after 30 seconds");
    quit(1);
}

// Step 3: Create mongotUser for the search sidecar (searchCoordinator role)
const adminDb = db.getSiblingDB("admin");

try {
    adminDb.getUser("mongotUser");
    print("mongotUser already exists.");
} catch (e) {
    adminDb.createUser({
        user: "mongotUser",
        pwd: "mongotPassword",
        roles: ["searchCoordinator"]
    });
    print("Created mongotUser with searchCoordinator role.");
}

// Step 4: Create the ERE application user
const ereDb = db.getSiblingDB("ere_prototype");

try {
    ereDb.getUser("ere");
    print("ere user already exists.");
} catch (e) {
    adminDb.createUser({
        user: "ere",
        pwd: "ere_dev_password",
        roles: [
            { role: "readWrite", db: "ere_prototype" },
            { role: "dbAdmin", db: "ere_prototype" }
        ]
    });
    print("Created ere user with readWrite + dbAdmin on ere_prototype.");
}

print("Initialization complete.");
