-- Existing configuration JSON and immutable revisions remain unchanged.
-- New optional V2 fields are validated with V1-preserving defaults in Pydantic.
CREATE TABLE IF NOT EXISTS rule_based_engine_ablation (
 id varchar(36) PRIMARY KEY, request_key varchar(100) NOT NULL UNIQUE,
 config_id varchar(36) NOT NULL REFERENCES rule_based_engine_config(id),
 config_version integer NOT NULL, snapshot jsonb NOT NULL, request jsonb NOT NULL,
 status varchar(20) NOT NULL, progress double precision NOT NULL DEFAULT 0,
 error text, results jsonb, created_at timestamptz NOT NULL, completed_at timestamptz
);
CREATE TABLE IF NOT EXISTS rule_based_engine_ablation_detail (
 comparison_id varchar(36) NOT NULL REFERENCES rule_based_engine_ablation(id),
 experiment varchar(20) NOT NULL, phase varchar(20) NOT NULL, kind varchar(20) NOT NULL,
 as_of varchar(40) NOT NULL, payload jsonb NOT NULL,
 PRIMARY KEY(comparison_id,experiment,phase,kind,as_of)
);
INSERT INTO rule_based_engine_migration(version) VALUES (3) ON CONFLICT DO NOTHING;
