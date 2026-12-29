ALTER TABLE artifacts
    ADD COLUMN IF NOT EXISTS storage_backend TEXT NOT NULL DEFAULT 'local',
    ADD COLUMN IF NOT EXISTS object_key TEXT NOT NULL DEFAULT '';

ALTER TABLE tasks
    ADD COLUMN IF NOT EXISTS required_platform TEXT NOT NULL DEFAULT '';

CREATE INDEX IF NOT EXISTS idx_tasks_platform_status ON tasks(status, required_platform);
