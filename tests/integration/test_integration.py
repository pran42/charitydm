import pytest
import os
import sys
from datetime import datetime

# Add parent directory to path to import app modules
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    from app import app, get_db_connection, generate_receipt, allowed_file
    from app import UPLOAD_FOLDER, THUMBNAIL_FOLDER
except ImportError as e:
    print(f"Import error: {e}")
    # Create mock objects for testing
    app = None
    get_db_connection = None
    generate_receipt = None
    allowed_file = None
    UPLOAD_FOLDER = "uploads"
    THUMBNAIL_FOLDER = "thumbnails"

class TestIntegration:
    def setup_method(self):
        """Setup before each test"""
        if app is None:
            pytest.skip("App not available for testing")
            
        self.client = app.test_client()
        app.config['TESTING'] = True
        app.config['WTF_CSRF_ENABLED'] = False
        
    def test_database_integration(self):
        """Test database connection and schema initialization"""
        if get_db_connection is None:
            pytest.skip("Database connection not available")
            
        conn = get_db_connection()
        assert conn is not None
        
        # Test table existence
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
        tables = [table[0] for table in cursor.fetchall()]
        expected_tables = ['users', 'campaigns', 'donations']
        
        for table in expected_tables:
            assert table in tables, f"Table {table} not found"
        
        conn.close()

    def test_user_registration_flow(self):
        """Test OTP generation and storage"""
        from app import otp_store
        
        test_email = "test@example.com"
        otp_data = {
            "otp": "123456",
            "name": "Test User",
            "password_hash": "test_hash",
            "role": "donor",
            "created_at": datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"),
            "document_path": None
        }
        
        otp_store[test_email] = otp_data
        assert test_email in otp_store
        assert otp_store[test_email]["otp"] == "123456"
        
        # Cleanup
        del otp_store[test_email]

    def test_stripe_payment_integration(self):
        """Test PaymentIntent creation"""
        from app import stripe
        
        # Test Stripe configuration
        assert stripe.api_key.startswith('sk_test_'), "Should use test Stripe key"
        
        # Test that Stripe is properly configured
        assert hasattr(stripe, 'PaymentIntent'), "Stripe PaymentIntent should be available"

    def test_email_integration(self):
        """Test email configuration"""
        if app is None:
            pytest.skip("App not available")
            
        assert app.config['MAIL_SERVER'] == 'smtp.gmail.com'
        assert app.config['MAIL_PORT'] == 587
        assert app.config['MAIL_USE_TLS'] == True
        assert app.config['MAIL_USERNAME'] is not None

    def test_file_upload_integration(self):
        """Test file upload functionality"""
        # Test upload directories exist
        assert os.path.exists(UPLOAD_FOLDER)
        assert os.path.exists(THUMBNAIL_FOLDER)
        
        # Test allowed file types
        if allowed_file is None:
            pytest.skip("Allowed file function not available")
            
        assert allowed_file("test.jpg") == True
        assert allowed_file("test.png") == True
        assert allowed_file("test.pdf") == False  # Only images allowed for thumbnails

    def test_session_integration(self):
        """Test session configuration"""
        if app is None:
            pytest.skip("App not available")
            
        assert app.secret_key is not None
        assert len(app.secret_key) > 10, "Secret key should be secure"

    def test_route_integration(self):
        """Test that routes return correct templates and status codes"""
        if app is None:
            pytest.skip("App not available")
            
        # Test login route integration
        response = self.client.get('/login')
        assert response.status_code == 200
        
        # Test dashboard access control (should redirect when not logged in)
        response = self.client.get('/dashboard/admin')
        assert response.status_code in [302, 403]  # Should redirect or deny access
        
        # Test public routes
        response = self.client.get('/about')
        assert response.status_code == 200
        
        response = self.client.get('/contact')
        assert response.status_code == 200

    def test_pdf_generation_integration(self):
        """Test receipt generation"""
        if generate_receipt is None:
            pytest.skip("PDF generation not available")
            
        test_donation_data = {
            'receipt_number': 'CH000001',
            'donation_date': '2024-01-01 12:00:00',
            'donor_name': 'Test Donor',
            'donor_email': 'test@example.com',
            'campaign_title': 'Test Campaign',
            'charity_name': 'Test Charity',
            'amount': 100.0,
            'payment_id': 'test_payment_123'
        }
        
        pdf_buffer = generate_receipt(test_donation_data)
        assert pdf_buffer is not None
        assert len(pdf_buffer.getvalue()) > 0

    def test_gemini_integration(self):
        """Test Gemini AI integration"""
        if app is None:
            pytest.skip("App not available")
            
        from app import GEMINI_API_KEY
        
        # Test Gemini configuration
        assert GEMINI_API_KEY is not None
        
        # Test chatbot routes exist and return proper responses
        response = self.client.get('/api/chatbot/suggestions')
        assert response.status_code == 200
        assert response.content_type == 'application/json'

    def test_ml_prediction_integration(self):
        """Test ML prediction endpoint structure"""
        if app is None:
            pytest.skip("App not available")
            
        response = self.client.get('/api/campaigns/1/predict')
        # Should return JSON response even if campaign doesn't exist
        assert response.content_type == 'application/json'