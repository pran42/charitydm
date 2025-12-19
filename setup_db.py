import sqlite3
import hashlib
import os

def setup_database():
    # Create database directory if it doesn't exist
    if not os.path.exists('database'):
        os.makedirs('database')
    
    conn = sqlite3.connect('database/charityhub.db')
    cursor = conn.cursor()
    
    # Users table
    cursor.execute('''
    CREATE TABLE users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        email TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        role TEXT NOT NULL CHECK(role IN ('admin','charity','donor')),
        status TEXT DEFAULT 'pending',
        document_path TEXT,
        created_at TEXT
    )
    ''')
    
    # Campaigns table (updated with category, is_emergency, and thumbnail_path)
    cursor.execute('''
    CREATE TABLE campaigns (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        charity_id INTEGER NOT NULL,
        title TEXT NOT NULL,
        description TEXT NOT NULL,
        category TEXT NOT NULL,
        is_emergency BOOLEAN DEFAULT 0,
        thumbnail_path TEXT,
        goal_amount REAL NOT NULL,
        raised_amount REAL DEFAULT 0,
        status TEXT DEFAULT 'active',
        created_at TEXT,
        FOREIGN KEY (charity_id) REFERENCES users (id)
    )
    ''')
    
    # Donations table (with donated_at column)
    cursor.execute('''
    CREATE TABLE donations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        donor_id INTEGER NOT NULL,
        campaign_id INTEGER NOT NULL,
        amount REAL NOT NULL,
        donated_at TEXT,
        payment_id TEXT,
        FOREIGN KEY (donor_id) REFERENCES users (id),
        FOREIGN KEY (campaign_id) REFERENCES campaigns (id)
    )
    ''')
    
    # Create admin user
    admin_password = hashlib.sha256("admin123".encode()).hexdigest()
    cursor.execute('''
    INSERT INTO users (name, email, password_hash, role, status, created_at)
    VALUES (?, ?, ?, ?, ?, ?)
    ''', ('Admin User', 'admin@charityhub.com', admin_password, 'admin', 'active', '2023-01-01 00:00:00'))
    
    conn.commit()
    conn.close()
    print("Database setup completed successfully!")
    print("Admin user created:")
    print("Email: admin@charityhub.com")
    print("Password: admin123")

if __name__ == "__main__":
    setup_database()