CREATE TABLE IF NOT EXISTS rule_based_engine_migration (
    version integer PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS rule_based_engine_config (
    id varchar(36) PRIMARY KEY, name varchar(80) NOT NULL,
    version integer NOT NULL CHECK(version > 0), active boolean NOT NULL DEFAULT false,
    parameters jsonb NOT NULL, created_at timestamptz NOT NULL, updated_at timestamptz NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS rule_based_engine_one_active ON rule_based_engine_config ((active)) WHERE active;
CREATE TABLE IF NOT EXISTS rule_based_engine_config_revision (
    config_id varchar(36) NOT NULL REFERENCES rule_based_engine_config(id),
    version integer NOT NULL, parameters jsonb NOT NULL, name varchar(80) NOT NULL,
    created_at timestamptz NOT NULL, PRIMARY KEY(config_id, version)
);
-- Results are in memory. Existing legacy result tables remain untouched.
INSERT INTO rule_based_engine_migration(version) VALUES (1) ON CONFLICT DO NOTHING;
