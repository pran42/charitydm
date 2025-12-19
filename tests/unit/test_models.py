import pytest
import os
import sys

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    from app import get_db_connection
except ImportError:
    get_db_connection = None

class TestModels:
    def test_user_creation(self):
        """Test user model operations"""
        if get_db_connection is None:
            pytest.skip("Database connection not available")
            
        conn = get_db_connection()
        
        try:
            # Test inserting a user
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO users (name, email, password_hash, role, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', ('Test User', 'test@example.com', 'hash123', 'donor', 'active', '2024-01-01 00:00:00'))
            
            conn.commit()
            
            # Verify the user was inserted
            user = conn.execute(
                "SELECT * FROM users WHERE email = ?", 
                ('test@example.com',)
            ).fetchone()
            
            assert user is not None
            assert user['name'] == 'Test User'
            assert user['role'] == 'donor'
            
        finally:
            # Cleanup
            conn.execute("DELETE FROM users WHERE email = ?", ('test@example.com',))
            conn.commit()
            conn.close()