// ServiceSpecification persistence — the TMF633 resource we need for M1.
//
// The row <-> API mapping is explicit rather than clever: TMF633 v4 has a fixed,
// documented shape, and spelling the fields out keeps database internals from
// leaking into the JSON contract.
//
// Writes are transactional because a specification owns child rows
// (relationships, characteristics, characteristic values) that must be saved
// or rolled back together.

import { randomUUID } from "node:crypto";
import pool, { query } from "./db.js";

const SPEC_COLUMNS = [
  "id", "href", "name", "description", "version", "is_bundle", "lifecycle_status",
  "last_update", "attachment", "constraint_ref", "entity_spec_relationship",
  "feature_specification", "related_party", "resource_specification",
  "service_level_specification", "target_entity_schema", "valid_for",
  "base_type", "schema_location", "type",
];

const snake = (s) => s.replace(/[A-Z]/g, (c) => "_" + c.toLowerCase());
const camel = (s) => s.replace(/_([a-z])/g, (_, c) => c.toUpperCase());

const JSONB_COLUMNS = new Set([
  "attachment", "constraint_ref", "entity_spec_relationship", "feature_specification",
  "related_party", "resource_specification", "service_level_specification",
  "target_entity_schema", "valid_for",
]);

/** service_specification row -> TMF633 JSON (children attached separately). */
function specToApi(row) {
  const out = {};
  for (const col of SPEC_COLUMNS) {
    let v = row[col];
    if (v === null || v === undefined) continue; // TMF omits absent optional fields
    // An unset array column defaults to '[]'::jsonb; omit it rather than emit an
    // empty array or an empty object, so the payload matches what a client set.
    if (Array.isArray(v) && v.length === 0) continue;
    if (typeof v === "object" && !Array.isArray(v) && Object.keys(v).length === 0) continue;
    if (col === "last_update" && v instanceof Date) v = v.toISOString();
    out[camel(col)] = v;
  }
  return out;
}

function groupBy(rows, key) {
  const m = new Map();
  for (const r of rows) {
    if (!m.has(r[key])) m.set(r[key], []);
    m.get(r[key]).push(r);
  }
  return m;
}

/** Attach serviceSpecRelationship + specCharacteristic (and their values). */
async function attachChildren(specs) {
  if (specs.length === 0) return specs;
  const ids = specs.map((s) => s.id);

  const [rels, chars] = await Promise.all([
    query(`SELECT * FROM service_spec_relationship WHERE service_spec_id = ANY($1) ORDER BY ordinal`, [ids]),
    query(`SELECT * FROM service_spec_characteristic WHERE service_spec_id = ANY($1) ORDER BY ordinal`, [ids]),
  ]);

  const charIds = chars.rows.map((c) => c.id);
  const vals = charIds.length
    ? await query(
        `SELECT * FROM service_spec_characteristic_value WHERE characteristic_id = ANY($1) ORDER BY ordinal`,
        [charIds],
      )
    : { rows: [] };

  const relBySpec = groupBy(rels.rows, "service_spec_id");
  const charBySpec = groupBy(chars.rows, "service_spec_id");
  const valByChar = groupBy(vals.rows, "characteristic_id");

  for (const spec of specs) {
    const specRels = relBySpec.get(spec.id) || [];
    if (specRels.length) {
      spec.serviceSpecRelationship = specRels.map((r) => ({
        ...(r.id ? { id: r.id } : {}),
        ...(r.target_href ? { href: r.target_href } : {}),
        name: r.target_name,
        ...(r.target_version ? { version: r.target_version } : {}),
        relationshipType: r.relationship_type,
        ...(r.role ? { role: r.role } : {}),
        ...(r.valid_for ? { validFor: r.valid_for } : {}),
      }));
    }

    const specChars = charBySpec.get(spec.id) || [];
    if (specChars.length) {
      spec.specCharacteristic = specChars.map((c) => ({
        id: c.id,
        name: c.name,
        ...(c.description ? { description: c.description } : {}),
        ...(c.value_type ? { valueType: c.value_type } : {}),
        ...(c.min_cardinality != null ? { minCardinality: c.min_cardinality } : {}),
        ...(c.max_cardinality != null ? { maxCardinality: c.max_cardinality } : {}),
        configurable: c.configurable,
        extensible: c.extensible,
        isUnique: c.is_unique,
        ...(c.regex ? { regex: c.regex } : {}),
        ...(valByChar.get(c.id) || []).length
          ? {
              characteristicValueSpecification: (valByChar.get(c.id) || []).map((v) => ({
                ...(v.value !== null ? { value: v.value } : {}),
                isDefault: v.is_default,
                ...(v.value_type ? { valueType: v.value_type } : {}),
                ...(v.unit_of_measure ? { unitOfMeasure: v.unit_of_measure } : {}),
              })),
            }
          : {},
      }));
    }
  }
  return specs;
}

// ------------------------------------------------------------------ reads

/** Query the TMF `fields` list into our column list; empty means "all". */
function selectColumns(fieldsParam) {
  if (!fieldsParam) return SPEC_COLUMNS;
  const wanted = new Set(fieldsParam.split(",").map((f) => snake(f.trim())).filter(Boolean));
  const cols = SPEC_COLUMNS.filter((c) => wanted.has(c));
  return cols.length ? cols : SPEC_COLUMNS;
}

export async function findSpecifications({ offset = 0, limit = 100, fields } = {}) {
  const cols = selectColumns(fields);
  const { rows } = await query(
    `SELECT ${cols.join(", ")} FROM service_specification
     ORDER BY name LIMIT $1 OFFSET $2`,
    [limit, offset],
  );
  const specs = rows.map(specToApi);
  // Only fetch children when the caller actually asked for those fields.
  if (!fields || /serviceSpecRelationship|specCharacteristic/.test(fields)) {
    await attachChildren(specs);
  }
  return specs;
}

export async function findSpecificationById(id) {
  const { rows } = await query(`SELECT * FROM service_specification WHERE id = $1`, [id]);
  if (rows.length === 0) return null;
  const specs = rows.map(specToApi);
  await attachChildren(specs);
  return specs[0];
}

export async function count() {
  const { rows } = await query(`SELECT count(*)::int AS n FROM service_specification`);
  return rows[0].n;
}

// ----------------------------------------------------------------- writes

/**
 * Create a ServiceSpecification with its children in one transaction.
 * Throws on duplicate id (HTTP 409 at the route layer).
 */
export async function createSpecification(body) {
  const client = await pool.connect();
  try {
    await client.query("BEGIN");

    const id = body.id || randomUUID();
    // last_update is DB-defaulted; version/is_bundle/lifecycle_status have
    // defaults too, so an omitted field must not be written as an explicit NULL.
    const DB_DEFAULTED = new Set(["last_update", "version", "is_bundle", "lifecycle_status"]);
    const cols = SPEC_COLUMNS.filter((c) => c !== "id" && c !== "last_update");
    const values = cols.map((c) => {
      const key = camel(c);
      const v = body[key];
      if (v === undefined || v === null) {
        if (DB_DEFAULTED.has(c)) return null; // handled below: omit the column
        return JSONB_COLUMNS.has(c) ? [] : null;
      }
      return JSONB_COLUMNS.has(c) ? JSON.stringify(v) : v;
    });

    // Drop columns whose value is undefined-and-defaulted so the column default applies.
    const insertCols = [];
    const insertVals = [];
    cols.forEach((c, i) => {
      const key = camel(c);
      if (DB_DEFAULTED.has(c) && (body[key] === undefined || body[key] === null)) return;
      insertCols.push(c);
      insertVals.push(values[i]);
    });

    const placeholders = insertCols.map((_, i) => `$${i + 2}`).join(", ");
    await client.query(
      `INSERT INTO service_specification (id, ${insertCols.join(", ")})
       VALUES ($1, ${placeholders})`,
      [id, ...insertVals],
    );

    for (const [i, rel] of (body.serviceSpecRelationship || []).entries()) {
      await client.query(
        `INSERT INTO service_spec_relationship
           (id, service_spec_id, target_id, target_href, target_name, target_version,
            relationship_type, role, valid_for, ordinal)
         VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)`,
        [
          rel.id || randomUUID(), id,
          rel.targetId || rel.id || "",
          rel.href || null, rel.name || null, rel.version || null,
          rel.relationshipType || "reliesOn", rel.role || null,
          rel.validFor ? JSON.stringify(rel.validFor) : null, i,
        ],
      );
    }

    for (const [i, ch] of (body.specCharacteristic || []).entries()) {
      const charId = ch.id || randomUUID();
      await client.query(
        `INSERT INTO service_spec_characteristic
           (id, service_spec_id, name, description, value_type, min_cardinality,
            max_cardinality, configurable, extensible, is_unique, regex, valid_for, ordinal)
         VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13)`,
        [
          charId, id, ch.name || "unnamed", ch.description || null, ch.valueType || null,
          ch.minCardinality ?? null, ch.maxCardinality ?? null,
          !!ch.configurable, !!ch.extensible, !!ch.isUnique, ch.regex || null,
          ch.validFor ? JSON.stringify(ch.validFor) : null, i,
        ],
      );
      for (const [j, v] of (ch.characteristicValueSpecification || []).entries()) {
        await client.query(
          `INSERT INTO service_spec_characteristic_value
             (id, characteristic_id, value, is_default, value_type, unit_of_measure,
              range_interval, value_from, value_to, valid_for, ordinal)
           VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)`,
          [
            randomUUID(), charId,
            v.value !== undefined ? JSON.stringify(v.value) : null,
            !!v.isDefault, v.valueType || null, v.unitOfMeasure || null,
            v.rangeInterval || null, v.valueFrom ?? null, v.valueTo ?? null,
            v.validFor ? JSON.stringify(v.validFor) : null, j,
          ],
        );
      }
    }

    await client.query("COMMIT");
    return findSpecificationById(id);
  } catch (err) {
    await client.query("ROLLBACK");
    throw err;
  } finally {
    client.release();
  }
}
