import unittest
import os
import tempfile
import sys
import sqlite3
import hashlib

sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from app import app

class SimpleCharityHubTest(unittest.TestCase):
    
    def setUp(self):
        self.db_fd, self.db_path = tempfile.mkstemp(suffix='.db')
        app.config['TESTING'] = True
        app.config['TEST_DATABASE'] = self.db_path
        self.app = app.test_client()
        self.setup_test_db()
    
    def tearDown(self):
        os.close(self.db_fd)
        if os.path.exists(self.db_path):
            os.unlink(self.db_path)
    
    def setup_test_db(self):
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        # Create tables
        cursor.execute('''
            CREATE TABLE users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT, email TEXT, password_hash TEXT, 
                role TEXT, status TEXT, created_at TEXT
            )
        ''')
        
        # Add single test user
        pwd_hash = hashlib.sha256('test123'.encode()).hexdigest()
        cursor.execute(
            "INSERT INTO users (name, email, password_hash, role, status) VALUES (?, ?, ?, ?, ?)",
            ('Test User', 'test@test.com', pwd_hash, 'donor', 'active')
        )
        
        conn.commit()
        conn.close()

    def test_basic_login(self):
        response = self.app.post('/login', data={
            'email': 'test@test.com', 
            'password': 'test123'
        })
        print(f"Login status: {response.status_code}")
        self.assertIn(response.status_code, [200, 302])

    def test_invalid_login(self):
        response = self.app.post('/login', data={
            'email': 'wrong@test.com', 
            'password': 'wrong'
        })
        self.assertEqual(response.status_code, 401)

    def test_home_redirect(self):
        response = self.app.get('/')
        self.assertEqual(response.status_code, 302)

if __name__ == '__main__':
    print("Running simplified tests...")
    unittest.main(verbosity=2)