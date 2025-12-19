import os
import tempfile

# Test configuration
TEST_DB_PATH = "test_charityhub.db"
TEST_UPLOAD_FOLDER = "test_uploads"
TEST_THUMBNAIL_FOLDER = "test_thumbnails"

# Test database setup
TEST_DB_SETUP = '''
    -- Users table
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        email TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        role TEXT NOT NULL,
        status TEXT DEFAULT 'active',
        created_at TEXT,
        document_path TEXT
    );

    -- Campaigns table
    CREATE TABLE IF NOT EXISTS campaigns (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        charity_id INTEGER NOT NULL,
        title TEXT NOT NULL,
        description TEXT NOT NULL,
        category TEXT NOT NULL,
        is_emergency INTEGER DEFAULT 0,
        thumbnail_path TEXT,
        goal_amount REAL NOT NULL,
        raised_amount REAL DEFAULT 0,
        status TEXT DEFAULT 'active',
        deadline TEXT,
        created_at TEXT,
        FOREIGN KEY (charity_id) REFERENCES users (id)
    );

    -- Donations table
    CREATE TABLE IF NOT EXISTS donations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        donor_id INTEGER NOT NULL,
        campaign_id INTEGER NOT NULL,
        amount REAL NOT NULL,
        donated_at TEXT,
        payment_id TEXT,
        FOREIGN KEY (donor_id) REFERENCES users (id),
        FOREIGN KEY (campaign_id) REFERENCES campaigns (id)
    );
'''

# Test data
TEST_USERS = [
    ('Admin User', 'admin@test.com', 'admin_hash', 'admin', 'active', '2023-01-01 00:00:00', None),
    ('Charity Org', 'charity@test.com', 'charity_hash', 'charity', 'active', '2023-01-01 00:00:00', 'doc.pdf'),
    ('Test Donor', 'donor@test.com', 'donor_hash', 'donor', 'active', '2023-01-01 00:00:00', None)
]

TEST_CAMPAIGNS = [
    (2, 'Test Campaign', 'Test Description', 'Education', 0, None, 10000.0, 0.0, 'active', '2024-12-31', '2023-01-01 00:00:00'),
    (2, 'Emergency Campaign', 'Emergency Description', 'Healthcare', 1, None, 5000.0, 0.0, 'active', '2023-12-31', '2023-01-01 00:00:00')
]

TEST_DONATIONS = [
    (3, 1, 100.0, '2023-01-01 10:00:00', 'pay_123'),
    (3, 2, 200.0, '2023-01-02 10:00:00', 'pay_456')
]