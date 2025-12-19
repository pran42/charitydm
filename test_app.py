import unittest
import os
import tempfile
import sys
import sqlite3
import hashlib

sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from app import app

class CharityHubTestCase(unittest.TestCase):
    
    def setUp(self):
        """Set up test environment"""
        # Create a FRESH temporary database for each test
        self.db_fd, self.db_path = tempfile.mkstemp(suffix='.db')
        
        # Configure app for testing
        app.config['TESTING'] = True
        app.config['WTF_CSRF_ENABLED'] = False
        app.config['TEST_DATABASE'] = self.db_path
        app.config['SECRET_KEY'] = 'test-secret-key'
        
        self.app = app.test_client()
        self.init_test_database()
    
    def tearDown(self):
        """Clean up after tests"""
        os.close(self.db_fd)
        if os.path.exists(self.db_path):
            os.unlink(self.db_path)
    
    def init_test_database(self):
        """Initialize FRESH test database"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        # Drop tables if they exist to start fresh
        cursor.execute("DROP TABLE IF EXISTS donations")
        cursor.execute("DROP TABLE IF EXISTS campaigns") 
        cursor.execute("DROP TABLE IF EXISTS users")
        
        # Create fresh tables
        cursor.execute('''
            CREATE TABLE users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL,
                status TEXT DEFAULT 'active',
                created_at TEXT,
                document_path TEXT
            )
        ''')
        
        cursor.execute('''
            CREATE TABLE campaigns (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                charity_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                description TEXT,
                category TEXT,
                is_emergency INTEGER DEFAULT 0,
                thumbnail_path TEXT,
                goal_amount REAL DEFAULT 0,
                raised_amount REAL DEFAULT 0,
                status TEXT DEFAULT 'active',
                deadline TEXT,
                created_at TEXT
            )
        ''')
        
        cursor.execute('''
            CREATE TABLE donations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                donor_id INTEGER NOT NULL,
                campaign_id INTEGER NOT NULL,
                amount REAL NOT NULL,
                donated_at TEXT,
                payment_id TEXT
            )
        ''')
        
        # Create FRESH test data
        donor_hash = hashlib.sha256('donor123'.encode()).hexdigest()
        charity_hash = hashlib.sha256('charity123'.encode()).hexdigest()
        admin_hash = hashlib.sha256('admin123'.encode()).hexdigest()
        
        # Insert test users
        test_users = [
            ('Admin User', 'admin@test.com', admin_hash, 'admin', 'active', '2023-01-01 00:00:00', None),
            ('Test Charity', 'charity@test.com', charity_hash, 'charity', 'active', '2023-01-01 00:00:00', None),
            ('Test Donor', 'donor@test.com', donor_hash, 'donor', 'active', '2023-01-01 00:00:00', None)
        ]
        
        for user in test_users:
            try:
                cursor.execute('''
                    INSERT INTO users (name, email, password_hash, role, status, created_at, document_path)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                ''', user)
            except sqlite3.IntegrityError:
                # Skip if user already exists (shouldn't happen with fresh DB)
                pass
        
        # Insert test campaign
        cursor.execute('''
            INSERT INTO campaigns (charity_id, title, description, category, goal_amount, raised_amount, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ''', (2, 'Test Campaign', 'Test Description', 'Education', 1000.0, 500.0, 'active', '2023-01-01 00:00:00'))
        
        conn.commit()
        conn.close()

    def test_login_success(self):
        """Test successful login"""
        response = self.app.post('/login', data={
            'email': 'donor@test.com',
            'password': 'donor123'
        }, follow_redirects=False)
        
        # Should redirect after successful login
        self.assertEqual(response.status_code, 302)
        self.assertIn('/dashboard', response.location)

    def test_login_failure(self):
        """Test failed login"""
        response = self.app.post('/login', data={
            'email': 'nonexistent@test.com',
            'password': 'wrongpassword'
        })
        self.assertEqual(response.status_code, 401)

    # Add other basic tests...

if __name__ == '__main__':
    unittest.main(verbosity=2)