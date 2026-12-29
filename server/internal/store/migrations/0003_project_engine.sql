ALTER TABLE projects
    ADD COLUMN IF NOT EXISTS engine TEXT NOT NULL DEFAULT 'godot',
    ADD COLUMN IF NOT EXISTS engine_config JSONB NOT NULL DEFAULT '{}'::jsonb,
    ADD COLUMN IF NOT EXISTS target_platforms JSONB NOT NULL DEFAULT '["web"]'::jsonb;

ALTER TABLE builds
    ADD COLUMN IF NOT EXISTS deliverables JSONB NOT NULL DEFAULT '[]'::jsonb;
