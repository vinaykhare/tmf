// TMF633 Service Catalog Management API — the subset M1 needs.
//
// Served: GET/POST /serviceSpecification, GET /serviceSpecification/{id}, /healthz.
// The full TMF633 surface (catalog, category, candidate, hub, import/export) is
// declared in the Component CR's OAS but not implemented yet — see M1-design.md.
//
// Path handling: the Canvas forwards the public prefix unchanged
//   /<release>-<component>/tmf-api/serviceCatalogManagement/v4/...
// so routes are mounted on a router that is entered from any path ending in the
// TMF base. The app therefore works both behind the gateway and when called
// directly at "/".

import express from "express";
import { waitForDb } from "./db.js";
import {
  findSpecifications, findSpecificationById, createSpecification, count,
} from "./specifications.js";

const app = express();
app.use(express.json({ limit: "2mb" }));

const PORT = Number(process.env.PORT || 8080);
const BASE = "/tmf-api/serviceCatalogManagement/v4";
const HEALTH_PATH = process.env.HEALTH_PATH || "/healthz";
const TMF_SUFFIX = new RegExp(`${BASE}(?=/|$)`);

// --- error mapping -------------------------------------------------------
function sendError(res, err) {
  // 23505 = unique_violation, the TMF-idiomatic "already exists"
  if (err.code === "23505") {
    return res.status(409).json({ code: "409", reason: "An object with this id already exists" });
  }
  console.error("[error]", err);
  return res.status(500).json({ code: "500", reason: err.message });
}

// --- health --------------------------------------------------------------
app.get(HEALTH_PATH, async (_req, res) => {
  try {
    const n = await count();
    res.json({ status: "ok", specifications: n });
  } catch (err) {
    res.status(503).json({ status: "degraded", error: err.message });
  }
});

// --- TMF routes on a router ---------------------------------------------
const tmf = express.Router();

tmf.get("/serviceSpecification", async (req, res) => {
  try {
    const offset = Number(req.query.offset || 0);
    const limit = Math.min(Number(req.query.limit || 100), 1000);
    const specs = await findSpecifications({ offset, limit, fields: req.query.fields });
    res.set("X-Total-Count", String(await count()));
    res.json(specs);
  } catch (err) { sendError(res, err); }
});

tmf.get("/serviceSpecification/:id", async (req, res) => {
  try {
    const spec = await findSpecificationById(req.params.id);
    if (!spec) {
      return res.status(404).json({ code: "404", reason: "ServiceSpecification not found" });
    }
    res.json(spec);
  } catch (err) { sendError(res, err); }
});

tmf.post("/serviceSpecification", async (req, res) => {
  try {
    const body = req.body?.serviceSpecification ?? req.body;
    if (!body || typeof body !== "object" || Array.isArray(body)) {
      return res.status(400).json({ code: "400", reason: "Expected a ServiceSpecification object" });
    }
    if (!body.name) {
      return res.status(400).json({ code: "400", reason: "ServiceSpecification.name is required" });
    }
    const created = await createSpecification(body);
    res.status(201).location(`${BASE}/serviceSpecification/${created.id}`).json(created);
  } catch (err) { sendError(res, err); }
});

// Enter the TMF router from any prefix that ends at the TMF base, before Express
// resolves the path against the router's own mount point.
app.use((req, _res, next) => {
  const m = TMF_SUFFIX.exec(req.url);
  if (m) {
    // Rewrite in place to the router's mount-relative path.
    req.url = req.url.slice(m.index + m[0].length) || "/";
    req.originalUrl = req.url;
    return tmf(req, _res, next);
  }
  next();
});

// --- boot ----------------------------------------------------------------
const server = app.listen(PORT, () => {
  console.log(`[tmf633] listening on :${PORT}${BASE}`);
});

waitForDb()
  .then(() => console.log("[tmf633] ready"))
  .catch((err) => {
    console.error("[tmf633] database unreachable at boot:", err.message);
    // Stay up and keep retrying through /healthz rather than crash-looping.
  });

for (const sig of ["SIGTERM", "SIGINT"]) {
  process.on(sig, () => {
    console.log(`[tmf633] ${sig} - shutting down`);
    server.close(() => process.exit(0));
  });
}

export { app, tmf };
