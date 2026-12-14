// Seed the sample catalog through the TMF633 API (not by writing SQL).
//
// Seed-via-API means the stored data is, by construction, data the API accepts and
// can return: if the seed succeeds, GET /serviceSpecification will show it.
//
// Idempotent: each specification is POSTed only if it is not already present.
// Runs as a Kubernetes Job after the API Deployment reports Ready.

const BASE = process.env.API_BASE
  || "http://localhost:8080/tmf-api/serviceCatalogManagement/v4";

// The pair the SOM will work with in M2: a customer-facing service that relies on
// one resource-facing service. Shape follows TMF633 v4 ServiceSpecification, where
// a relationship is a ServiceSpecificationRef {id, href, name, version}.
const RFS = {
  id: "rfs-ftth-access",
  name: "RFS_FTTH_Access",
  description: "Resource-facing fibre-to-the-home access service.",
  version: "1.0",
  isBundle: false,
  lifecycleStatus: "active",
  specCharacteristic: [
    { name: "Port", valueType: "string", configurable: true, extensible: false, isUnique: true },
  ],
};

const CFS = {
  id: "cfs-fibre-broadband",
  name: "CFS_Fiber_Broadband",
  description: "Customer-facing fibre broadband service delivered over FTTH.",
  version: "1.0",
  isBundle: false,
  lifecycleStatus: "active",
  specCharacteristic: [
    { name: "DownloadSpeed", valueType: "integer", configurable: true, extensible: false, isUnique: false, minCardinality: 1, maxCardinality: 1 },
  ],
  serviceSpecRelationship: [
    {
      id: "rfs-ftth-access",
      href: `${BASE}/serviceSpecification/rfs-ftth-access`,
      name: "RFS_FTTH_Access",
      version: "1.0",
      relationshipType: "reliesOn",
    },
  ],
};

async function exists(id) {
  const res = await fetch(`${BASE}/serviceSpecification/${id}`);
  return res.status === 200;
}

async function post(spec) {
  const res = await fetch(`${BASE}/serviceSpecification`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(spec),
  });
  const text = await res.text();
  if (!res.ok) throw new Error(`POST ${spec.id} -> ${res.status}: ${text}`);
  console.log(`[seed] created ${spec.id}`);
}

async function main() {
  for (const spec of [RFS, CFS]) {
    if (await exists(spec.id)) {
      console.log(`[seed] ${spec.id} already present, skipping`);
      continue;
    }
    await post(spec);
  }
  const res = await fetch(`${BASE}/serviceSpecification`);
  const all = await res.json();
  console.log(`[seed] catalog now has ${all.length} specification(s): ${all.map((s) => s.name).join(", ")}`);
}

main().catch((err) => {
  console.error("[seed] failed:", err.message);
  process.exit(1);
});
