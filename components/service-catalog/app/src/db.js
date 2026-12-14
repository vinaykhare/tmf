// Database access for the TMF633 service catalog.
//
// Uses a connection pool and a small retry loop, because in Kubernetes the app and
// Postgres start in unspecified order: a hard failure on first connect turns into a
// CrashLoopBackOff that masks the real problem.

import pg from "pg";

const { Pool } = pg;

const pool = new Pool({
  host: process.env.PGHOST || "localhost",
  port: Number(process.env.PGPORT || 5432),
  user: process.env.PGUSER || "svccat",
  password: process.env.PGPASSWORD || "svccat",
  database: process.env.PGDATABASE || "servicecatalog",
  max: 5,
  idleTimeoutMillis: 30_000,
  connectionTimeoutMillis: 5_000,
});

pool.on("error", (err) => {
  console.error("[db] idle client error", err.message);
});

export async function query(text, params) {
  return pool.query(text, params);
}

/**
 * Block until the database answers, or give up after `attempts`.
 * Returns true on success so callers can decide whether to serve.
 */
export async function waitForDb({ attempts = 60, delayMs = 2000 } = {}) {
  for (let i = 1; i <= attempts; i++) {
    try {
      await pool.query("SELECT 1");
      console.log(`[db] connected after ${i} attempt(s)`);
      return true;
    } catch (err) {
      if (i === attempts) throw err;
      console.log(`[db] not ready (${err.code || err.message}); retry ${i}/${attempts}`);
      await new Promise((r) => setTimeout(r, delayMs));
    }
  }
  return false;
}

export async function closePool() {
  await pool.end();
}

export default pool;
