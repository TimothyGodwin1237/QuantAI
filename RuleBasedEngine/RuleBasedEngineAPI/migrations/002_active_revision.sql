ALTER TABLE rule_based_engine_config ADD COLUMN IF NOT EXISTS active_version integer;
UPDATE rule_based_engine_config SET active_version=version WHERE active=true AND active_version IS NULL;
INSERT INTO rule_based_engine_migration(version) VALUES (2) ON CONFLICT DO NOTHING;
