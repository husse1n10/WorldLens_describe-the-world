-- Replace the password before running once as a MySQL administrator.
CREATE DATABASE IF NOT EXISTS describes_world CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER IF NOT EXISTS 'world_app'@'localhost' IDENTIFIED BY 'CHANGE_THIS_PASSWORD';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, INDEX, REFERENCES, ALTER ON describes_world.* TO 'world_app'@'localhost';
-- After python scripts/init_db.py:
-- REVOKE CREATE, INDEX, REFERENCES, ALTER ON describes_world.* FROM 'world_app'@'localhost';
