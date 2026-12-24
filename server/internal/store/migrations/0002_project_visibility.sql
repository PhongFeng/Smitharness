ALTER TABLE projects
    ADD COLUMN IF NOT EXISTS repo_visibility TEXT NOT NULL DEFAULT 'private';
