import unittest
import os
import tempfile
import sys
import sqlite3
import hashlib
from unittest.mock import patch, MagicMock

sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from app import app, get_db_connection

class ComprehensiveCharityHubTest(unittest.TestCase):
    
    def setUp(self):
        """Set up test environment for all tests"""
        self.db_fd, self.db_path = tempfile.mkstemp(suffix='.db')
        
        # Configure app for testing
        app.config['TESTING'] = True
        app.config['WTF_CSRF_ENABLED'] = False
        app.config['TEST_DATABASE'] = self.db_path
        app.config['SECRET_KEY'] = 'test-secret-key'
        
        self.app = app.test_client()
        self.setup_complete_test_data()
    
    def tearDown(self):
        os.close(self.db_fd)
        if os.path.exists(self.db_path):
            os.unlink(self.db_path)
    
    def setup_complete_test_data(self):
        """Setup comprehensive test data"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        # Drop and recreate all tables
        cursor.execute("DROP TABLE IF EXISTS donations")
        cursor.execute("DROP TABLE IF EXISTS campaigns") 
        cursor.execute("DROP TABLE IF EXISTS users")
        
        # Create tables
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
        
        # Create test users
        donor_hash = hashlib.sha256('donor123'.encode()).hexdigest()
        charity_hash = hashlib.sha256('charity123'.encode()).hexdigest()
        admin_hash = hashlib.sha256('admin123'.encode()).hexdigest()
        pending_charity_hash = hashlib.sha256('pending123'.encode()).hexdigest()
        
        users = [
            ('Admin User', 'admin@test.com', admin_hash, 'admin', 'active', '2023-01-01 00:00:00', None),
            ('Active Charity', 'charity@test.com', charity_hash, 'charity', 'active', '2023-01-01 00:00:00', 'doc.pdf'),
            ('Pending Charity', 'pending@test.com', pending_charity_hash, 'charity', 'pending', '2023-01-01 00:00:00', 'doc.pdf'),
            ('Test Donor', 'donor@test.com', donor_hash, 'donor', 'active', '2023-01-01 00:00:00', None)
        ]
        
        for user in users:
            cursor.execute('''
                INSERT INTO users (name, email, password_hash, role, status, created_at, document_path)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            ''', user)
        
        # Create test campaigns
        campaigns = [
            (2, 'Education Campaign', 'Help children education', 'Education', 0, None, 5000.0, 2500.0, 'active', '2023-12-31', '2023-01-01 00:00:00'),
            (2, 'Emergency Relief', 'Urgent disaster relief', 'Disaster', 1, None, 10000.0, 5000.0, 'active', '2023-11-30', '2023-01-01 00:00:00'),
            (2, 'Completed Campaign', 'Already completed', 'Health', 0, None, 2000.0, 2000.0, 'completed', '2023-10-31', '2023-01-01 00:00:00')
        ]
        
        for campaign in campaigns:
            cursor.execute('''
                INSERT INTO campaigns (charity_id, title, description, category, is_emergency, thumbnail_path, goal_amount, raised_amount, status, deadline, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', campaign)
        
        # Create test donations
        donations = [
            (4, 1, 100.0, '2023-01-01 00:00:00', 'pay_123'),
            (4, 1, 200.0, '2023-01-02 00:00:00', 'pay_124'),
            (4, 2, 500.0, '2023-01-03 00:00:00', 'pay_125')
        ]
        
        for donation in donations:
            cursor.execute('''
                INSERT INTO donations (donor_id, campaign_id, amount, donated_at, payment_id)
                VALUES (?, ?, ?, ?, ?)
            ''', donation)
        
        conn.commit()
        conn.close()
        print("✅ Comprehensive test data setup complete")

    # ==================== AUTHENTICATION TESTS ====================
    
    def test_successful_login(self):
        """Test successful login for all roles"""
        test_cases = [
            ('admin@test.com', 'admin123', '/dashboard/admin'),
            ('charity@test.com', 'charity123', '/dashboard/charity'),
            ('donor@test.com', 'donor123', '/dashboard/user')
        ]
        
        for email, password, expected_redirect in test_cases:
            with self.subTest(email=email):
                response = self.app.post('/login', data={
                    'email': email,
                    'password': password
                }, follow_redirects=False)
                
                self.assertEqual(response.status_code, 302)
                self.assertIn(expected_redirect, response.location)
                print(f"✅ Login successful for {email}")

    def test_failed_login(self):
        """Test various login failure scenarios"""
        # Wrong password
        response = self.app.post('/login', data={
            'email': 'donor@test.com',
            'password': 'wrongpassword'
        })
        self.assertEqual(response.status_code, 401)
        
        # Non-existent user
        response = self.app.post('/login', data={
            'email': 'nonexistent@test.com',
            'password': 'anypassword'
        })
        self.assertEqual(response.status_code, 401)
        print("✅ Login failures handled correctly")

    def test_logout(self):
        """Test logout functionality"""
        # First login
        with self.app.session_transaction() as sess:
            sess['user_id'] = 4
            sess['role'] = 'donor'
            sess['name'] = 'Test Donor'
        
        response = self.app.get('/logout', follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Login', response.data)
        print("✅ Logout working correctly")

    # ==================== DASHBOARD ACCESS TESTS ====================
    
    def test_role_based_dashboard_access(self):
        """Test that users can only access their designated dashboards"""
        test_cases = [
            ('admin', 1, '/dashboard/admin', 200),
            ('charity', 2, '/dashboard/charity', 200),
            ('donor', 4, '/dashboard/user', 200),
            ('donor', 4, '/dashboard/admin', 403),  # Should be forbidden
            ('charity', 2, '/dashboard/user', 403)   # Should be forbidden
        ]
        
        for role, user_id, route, expected_status in test_cases:
            with self.subTest(role=role, route=route):
                with self.app.session_transaction() as sess:
                    sess['user_id'] = user_id
                    sess['role'] = role
                    sess['name'] = f'Test {role}'
                
                response = self.app.get(route)
                self.assertEqual(response.status_code, expected_status)
        print("✅ Role-based access control working")

    def test_pending_charity_restrictions(self):
        """Test that pending charities are restricted"""
        with self.app.session_transaction() as sess:
            sess['user_id'] = 3  # Pending charity
            sess['role'] = 'charity'
            sess['name'] = 'Pending Charity'
        
        response = self.app.get('/dashboard/charity')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'pending approval', response.data)
        print("✅ Pending charity restrictions working")

    # ==================== CAMPAIGN TESTS ====================
    
    def test_campaign_creation(self):
        """Test campaign creation by active charity"""
        with self.app.session_transaction() as sess:
            sess['user_id'] = 2
            sess['role'] = 'charity'
            sess['name'] = 'Active Charity'
        
        response = self.app.post('/create_campaign', data={
            'title': 'New Test Campaign',
            'description': 'Test campaign description',
            'category': 'Environment',
            'goal_amount': 3000.0,
            'is_emergency': 0
        }, follow_redirects=True)
        
        self.assertEqual(response.status_code, 200)
        print("✅ Campaign creation working")

    def test_pending_charity_cannot_create_campaigns(self):
        """Test that pending charities cannot create campaigns"""
        with self.app.session_transaction() as sess:
            sess['user_id'] = 3
            sess['role'] = 'charity'
            sess['name'] = 'Pending Charity'
        
        response = self.app.post('/create_campaign', data={
            'title': 'Should Fail Campaign',
            'description': 'This should not work',
            'category': 'Environment',
            'goal_amount': 1000.0
        })
        
        self.assertIn(b'not yet approved', response.data)
        print("✅ Pending charity campaign creation blocked")

    def test_campaign_listing(self):
        """Test campaign listing for different user types"""
        # Test donor view
        with self.app.session_transaction() as sess:
            sess['user_id'] = 4
            sess['role'] = 'donor'
        
        response = self.app.get('/campaigns')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Education Campaign', response.data)
        print("✅ Campaign listing for donors working")

    def test_emergency_campaigns_filter(self):
        """Test emergency campaigns page"""
        with self.app.session_transaction() as sess:
            sess['user_id'] = 4
            sess['role'] = 'donor'
        
        response = self.app.get('/emergency')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Emergency Relief', response.data)
        print("✅ Emergency campaigns filter working")

    # ==================== DONATION TESTS ====================
    
    @patch('app.stripe.PaymentIntent.create')
    def test_payment_intent_creation(self, mock_stripe):
        """Test Stripe payment intent creation"""
        mock_stripe.return_value = {'client_secret': 'test_secret_123'}
        
        with self.app.session_transaction() as sess:
            sess['user_id'] = 4
            sess['role'] = 'donor'
        
        response = self.app.post('/create_payment_intent/1', data={
            'amount': 50.0,
            'campaign_name': 'Education Campaign'
        })
        
        self.assertEqual(response.status_code, 200)
        mock_stripe.assert_called_once()
        print("✅ Payment intent creation working")

    def test_donation_history(self):
        """Test donation history page"""
        with self.app.session_transaction() as sess:
            sess['user_id'] = 4
            sess['role'] = 'donor'
        
        response = self.app.get('/history')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'100.0', response.data)  # Should show donation amounts
        print("✅ Donation history working")

    def test_donation_processing(self):
        """Test simple donation processing"""
        with self.app.session_transaction() as sess:
            sess['user_id'] = 4
            sess['role'] = 'donor'
        
        response = self.app.post('/donate/1', data={
            'amount': 150.0
        }, follow_redirects=True)
        
        self.assertEqual(response.status_code, 200)
        print("✅ Donation processing working")

    # ==================== ADMIN FUNCTIONALITY TESTS ====================
    
    def test_admin_dashboard_stats(self):
        """Test admin dashboard statistics"""
        with self.app.session_transaction() as sess:
            sess['user_id'] = 1
            sess['role'] = 'admin'
            sess['name'] = 'Admin User'
        
        response = self.app.get('/dashboard/admin')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Pending Charities', response.data)
        print("✅ Admin dashboard working")

    def test_charity_approval(self):
        """Test charity approval by admin"""
        with self.app.session_transaction() as sess:
            sess['user_id'] = 1
            sess['role'] = 'admin'
        
        response = self.app.post('/approve_charity/3')  # Approve pending charity
        self.assertEqual(response.status_code, 302)  # Should redirect
        self.assertIn('/dashboard/admin', response.location)
        print("✅ Charity approval working")

    def test_charity_rejection(self):
        """Test charity rejection by admin"""
        with self.app.session_transaction() as sess:
            sess['user_id'] = 1
            sess['role'] = 'admin'
        
        response = self.app.post('/reject_charity/3')  # Reject pending charity
        self.assertEqual(response.status_code, 302)
        self.assertIn('/dashboard/admin', response.location)
        print("✅ Charity rejection working")

    # ==================== ANALYTICS & REPORTS TESTS ====================
    
    def test_charity_analytics(self):
        """Test charity analytics page"""
        with self.app.session_transaction() as sess:
            sess['user_id'] = 2
            sess['role'] = 'charity'
        
        response = self.app.get('/analytics')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Analytics', response.data)
        print("✅ Charity analytics working")

    def test_supporters_page(self):
        """Test supporters listing for charities"""
        with self.app.session_transaction() as sess:
            sess['user_id'] = 2
            sess['role'] = 'charity'
        
        response = self.app.get('/supporters')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Supporters', response.data)
        print("✅ Supporters page working")

    def test_donations_page(self):
        """Test donations listing"""
        with self.app.session_transaction() as sess:
            sess['user_id'] = 2
            sess['role'] = 'charity'
        
        response = self.app.get('/donations')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Donations', response.data)
        print("✅ Donations page working")

    # ==================== AI/ML FEATURES TESTS ====================
    
    def test_recommendation_system(self):
        """Test AI recommendation system"""
        # This will test if the recommender initializes without errors
        from app import recommender
        self.assertIsNotNone(recommender)
        print("✅ Recommendation system initialized")

    def test_fraud_detection(self):
        """Test fraud detection system"""
        from app import fraud_detector
        self.assertIsNotNone(fraud_detector)
        print("✅ Fraud detection system initialized")

    def test_success_prediction(self):
        """Test campaign success prediction"""
        from app import success_predictor
        self.assertIsNotNone(success_predictor)
        print("✅ Success prediction system initialized")

    # ==================== UTILITY & MISC TESTS ====================
    
    def test_static_pages(self):
        """Test static pages accessibility"""
        pages = ['/about', '/contact', '/impact']
        
        for page in pages:
            with self.subTest(page=page):
                response = self.app.get(page)
                self.assertEqual(response.status_code, 200)
        print("✅ Static pages working")

    def test_file_upload_validation(self):
        """Test file upload validation"""
        from app import allowed_file
        
        self.assertTrue(allowed_file('image.jpg'))
        self.assertTrue(allowed_file('photo.png'))
        self.assertFalse(allowed_file('document.pdf'))
        self.assertFalse(allowed_file('script.exe'))
        print("✅ File upload validation working")

    def test_database_operations(self):
        """Test basic database operations"""
        conn = get_db_connection()
        
        # Test user count
        users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        self.assertEqual(users, 4)
        
        # Test campaign count
        campaigns = conn.execute("SELECT COUNT(*) FROM campaigns").fetchone()[0]
        self.assertEqual(campaigns, 3)
        
        # Test donation count
        donations = conn.execute("SELECT COUNT(*) FROM donations").fetchone()[0]
        self.assertEqual(donations, 3)
        
        conn.close()
        print("✅ Database operations working")

    def test_error_handling(self):
        """Test error handling for invalid routes"""
        response = self.app.get('/nonexistent-route')
        self.assertEqual(response.status_code, 404)
        print("✅ Error handling working")

    def test_session_management(self):
        """Test session management"""
        with self.app.session_transaction() as sess:
            sess['user_id'] = 4
            sess['role'] = 'donor'
            sess['name'] = 'Test Donor'
        
        # Access protected route
        response = self.app.get('/dashboard/user')
        self.assertEqual(response.status_code, 200)
        print("✅ Session management working")

    # ==================== INTEGRATION TESTS ====================
    
    def test_complete_user_journey(self):
        """Test complete user journey from login to donation"""
        # Login as donor
        response = self.app.post('/login', data={
            'email': 'donor@test.com',
            'password': 'donor123'
        }, follow_redirects=True)
        
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Dashboard', response.data)
        
        # View campaigns
        response = self.app.get('/campaigns')
        self.assertEqual(response.status_code, 200)
        
        # View donation history
        response = self.app.get('/history')
        self.assertEqual(response.status_code, 200)
        
        print("✅ Complete user journey working")

    def test_charity_workflow(self):
        """Test complete charity workflow"""
        # Login as charity
        response = self.app.post('/login', data={
            'email': 'charity@test.com',
            'password': 'charity123'
        }, follow_redirects=True)
        
        self.assertEqual(response.status_code, 200)
        
        # View analytics
        response = self.app.get('/analytics')
        self.assertEqual(response.status_code, 200)
        
        # View supporters
        response = self.app.get('/supporters')
        self.assertEqual(response.status_code, 200)
        
        print("✅ Charity workflow working")

    def test_admin_workflow(self):
        """Test complete admin workflow"""
        # Login as admin
        response = self.app.post('/login', data={
            'email': 'admin@test.com',
            'password': 'admin123'
        }, follow_redirects=True)
        
        self.assertEqual(response.status_code, 200)
        
        # View admin dashboard
        response = self.app.get('/dashboard/admin')
        self.assertEqual(response.status_code, 200)
        
        print("✅ Admin workflow working")

def run_all_tests():
    """Run all tests and provide summary"""
    print("🚀 Starting Comprehensive CharityHub Tests...")
    print("=" * 60)
    
    loader = unittest.TestLoader()
    suite = loader.loadTestsFromTestCase(ComprehensiveCharityHubTest)
    
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    
    print("=" * 60)
    print("📊 TEST SUMMARY:")
    print(f"Tests Run: {result.testsRun}")
    print(f"Failures: {len(result.failures)}")
    print(f"Errors: {len(result.errors)}")
    
    if result.failures:
        print("\n❌ FAILURES:")
        for test, traceback in result.failures:
            print(f"  {test}: {traceback.splitlines()[-1]}")
    
    if result.errors:
        print("\n⚠️  ERRORS:")
        for test, traceback in result.errors:
            print(f"  {test}: {traceback.splitlines()[-1]}")
    
    if result.wasSuccessful():
        print("\n🎉 ALL TESTS PASSED! CharityHub is working correctly.")
    else:
        print("\n🔧 Some tests need attention.")

if __name__ == '__main__':
    run_all_tests()