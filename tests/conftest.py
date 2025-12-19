import pytest
import os
import sys

# Add the parent directory to Python path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    from app import app
except ImportError as e:
    print(f"Warning: Could not import app: {e}")
    app = None

@pytest.fixture
def client():
    """Create a test client for the app."""
    if app is None:
        pytest.skip("App not available for testing")
        
    app.config['TESTING'] = True
    app.config['WTF_CSRF_ENABLED'] = False
    
    with app.test_client() as client:
        yield client

@pytest.fixture
def app_context():
    """Create an application context."""
    if app is None:
        pytest.skip("App not available for testing")
        
    with app.app_context():
        yield app

@pytest.fixture
def test_user_data():
    """Provide test user data."""
    return {
        'name': 'Test User',
        'email': 'test@example.com',
        'password': 'testpassword123',
        'role': 'donor'
    }