-- TMF633 Service Catalog v4 — relational schema.
--
-- IMPORTANT: TM Forum standardises the *API contract* (the TMF633 Open API / Swagger),
-- not the database. The SID model defines entities and relationships; the tables below
-- are our implementation of that model. Column sets mirror the TMF633 v4 resource
-- definitions one-for-one so a row round-trips to the API shape without translation.
--
-- Strategy: the scalar attributes of each TMF resource are real columns (queryable,
-- indexable, constrainable); the array-valued sub-resources are child tables where
-- they carry structure we query (spec relationships, characteristics), and JSONB
-- where they are free-form pass-through (attachments, relatedParty, validFor).
--
-- The seeded sample (CFS_Fiber_Broadband -> reliesOn -> RFS_FTTH_Access) is inserted
-- by a separate job through the API, not by this DDL.

CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- ---------------------------------------------------------------- catalogs
-- TMF633 ServiceCatalog. We keep a single root catalog row.
CREATE TABLE IF NOT EXISTS service_catalog (
    id               TEXT PRIMARY KEY,
    href             TEXT,
    name             TEXT        NOT NULL,
    description      TEXT,
    version          TEXT,
    lifecycle_status TEXT,
    last_update      TIMESTAMPTZ NOT NULL DEFAULT now(),
    valid_for        JSONB,
    related_party    JSONB,
    base_type        TEXT,
    schema_location  TEXT,
    type             TEXT
);

-- ---------------------------------------------------------------- categories
-- TMF633 ServiceCategory (self-referencing tree via parent_id).
CREATE TABLE IF NOT EXISTS service_category (
    id               TEXT PRIMARY KEY,
    href             TEXT,
    name             TEXT        NOT NULL,
    description      TEXT,
    version          TEXT,
    lifecycle_status TEXT,
    is_root          BOOLEAN     NOT NULL DEFAULT false,
    parent_id        TEXT REFERENCES service_category (id) ON DELETE SET NULL,
    last_update      TIMESTAMPTZ NOT NULL DEFAULT now(),
    valid_for        JSONB,
    related_party    JSONB,
    base_type        TEXT,
    schema_location  TEXT,
    type             TEXT
);

-- ------------------------------------------------------- service specifications
-- TMF633 ServiceSpecification, scalar attributes as columns.
CREATE TABLE IF NOT EXISTS service_specification (
    id                TEXT PRIMARY KEY,
    href              TEXT,
    name              TEXT        NOT NULL,
    description       TEXT,
    version           TEXT        NOT NULL DEFAULT '1.0',
    is_bundle         BOOLEAN     NOT NULL DEFAULT false,
    lifecycle_status  TEXT        NOT NULL DEFAULT 'active'
                      CHECK (lifecycle_status IN ('inStudy','inDesign','inTest','active','rejected','launched','retired','obsolete')),
    last_update       TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- free-form arrays: pass-through, never queried structurally
    attachment        JSONB NOT NULL DEFAULT '[]'::jsonb,
    constraint_ref    JSONB NOT NULL DEFAULT '[]'::jsonb,
    entity_spec_relationship JSONB NOT NULL DEFAULT '[]'::jsonb,
    feature_specification    JSONB NOT NULL DEFAULT '[]'::jsonb,
    related_party     JSONB NOT NULL DEFAULT '[]'::jsonb,
    resource_specification   JSONB NOT NULL DEFAULT '[]'::jsonb,
    service_level_specification JSONB NOT NULL DEFAULT '[]'::jsonb,
    target_entity_schema     JSONB,
    valid_for         JSONB,
    base_type         TEXT,
    schema_location   TEXT,
    type              TEXT
);

CREATE INDEX IF NOT EXISTS ix_service_specification_lifecycle
    ON service_specification (lifecycle_status);
CREATE INDEX IF NOT EXISTS ix_service_specification_name
    ON service_specification (lower(name));

-- ServiceSpecRelationship: the CFS -> RFS edge (relationshipType 'reliesOn').
CREATE TABLE IF NOT EXISTS service_spec_relationship (
    id                TEXT PRIMARY KEY,
    service_spec_id   TEXT NOT NULL REFERENCES service_specification (id) ON DELETE CASCADE,
    target_id         TEXT NOT NULL,              -- ServiceSpecificationRef.id
    target_href       TEXT,
    target_name       TEXT,
    target_version    TEXT,
    relationship_type TEXT NOT NULL,              -- e.g. reliesOn, substitutes, bundledBy
    role              TEXT,
    valid_for         JSONB,
    ordinal           INT  NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS ix_service_spec_relationship_source
    ON service_spec_relationship (service_spec_id);
CREATE INDEX IF NOT EXISTS ix_service_spec_relationship_target
    ON service_spec_relationship (target_id);

-- CharacteristicSpecification: structured, queryable, so a real child table.
CREATE TABLE IF NOT EXISTS service_spec_characteristic (
    id                TEXT PRIMARY KEY,
    service_spec_id   TEXT NOT NULL REFERENCES service_specification (id) ON DELETE CASCADE,
    name              TEXT NOT NULL,
    description       TEXT,
    value_type        TEXT,                       -- string | integer | boolean | ...
    min_cardinality   INT,
    max_cardinality   INT,
    configurable      BOOLEAN NOT NULL DEFAULT false,
    extensible        BOOLEAN NOT NULL DEFAULT false,
    is_unique         BOOLEAN NOT NULL DEFAULT false,
    regex             TEXT,
    valid_for         JSONB,
    ordinal           INT NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS ix_service_spec_characteristic_spec
    ON service_spec_characteristic (service_spec_id);

-- CharacteristicValueSpecification: allowed values of a characteristic.
CREATE TABLE IF NOT EXISTS service_spec_characteristic_value (
    id                 TEXT PRIMARY KEY,
    characteristic_id  TEXT NOT NULL REFERENCES service_spec_characteristic (id) ON DELETE CASCADE,
    value              JSONB,
    is_default         BOOLEAN NOT NULL DEFAULT false,
    value_type         TEXT,
    unit_of_measure    TEXT,
    range_interval     TEXT,
    value_from         INT,
    value_to           INT,
    valid_for          JSONB,
    ordinal            INT NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS ix_service_spec_characteristic_value_char
    ON service_spec_characteristic_value (characteristic_id);

-- ---------------------------------------------------------------- candidates
-- TMF633 ServiceCandidate: the sellable item that references one specification.
CREATE TABLE IF NOT EXISTS service_candidate (
    id                    TEXT PRIMARY KEY,
    href                  TEXT,
    name                  TEXT NOT NULL,
    description           TEXT,
    version               TEXT,
    lifecycle_status      TEXT NOT NULL DEFAULT 'active',
    last_update           TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- ServiceSpecificationRef, flattened
    spec_id               TEXT REFERENCES service_specification (id) ON DELETE SET NULL,
    spec_href             TEXT,
    spec_name             TEXT,
    spec_version          TEXT,
    category              JSONB NOT NULL DEFAULT '[]'::jsonb,
    valid_for             JSONB,
    base_type             TEXT,
    schema_location       TEXT,
    type                  TEXT
);

CREATE INDEX IF NOT EXISTS ix_service_candidate_spec
    ON service_candidate (spec_id);
