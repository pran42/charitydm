import unittest
import os
import sys
from test_app import CharityHubTestCase

class IntegrationTestCase(CharityHubTestCase):
    """Integration tests for complex workflows"""
    
    def test_complete_donation_workflow(self):
        """Test complete donation workflow from login to receipt"""
        # Login
        with self.app.session_transaction() as sess:
            sess['user_id'] = 3
            sess['role'] = 'donor'
            sess['name'] = 'Test Donor'
        
        # View campaigns
        response = self.app.get('/campaigns')
        self.assertEqual(response.status_code, 200)
        
        # Make donation
        response = self.app.post('/donate/1', data={
            'amount': 75.0
        }, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        
        # Check donation history
        response = self.app.get('/history')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'75.0', response.data)
    
    def test_charity_workflow(self):
        """Test complete charity workflow"""
        # Login as charity
        with self.app.session_transaction() as sess:
            sess['user_id'] = 2
            sess['role'] = 'charity'
            sess['status'] = 'active'
        
        # Create campaign
        response = self.app.post('/create_campaign', data={
            'title': 'Integration Test Campaign',
            'description': 'Test description for integration',
            'category': 'Animal Welfare',
            'goal_amount': 5000.0,
            'is_emergency': 0
        }, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        
        # View campaigns
        response = self.app.get('/campaigns')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Integration Test Campaign', response.data)
        
        # Check analytics
        response = self.app.get('/analytics')
        self.assertEqual(response.status_code, 200)
    
    def test_admin_workflow(self):
        """Test complete admin workflow"""
        # Login as admin
        with self.app.session_transaction() as sess:
            sess['user_id'] = 1
            sess['role'] = 'admin'
        
        # View dashboard
        response = self.app.get('/dashboard/admin')
        self.assertEqual(response.status_code, 200)
        
        # View all users
        response = self.app.get('/dashboard/admin')
        self.assertIn(b'admin@test.com', response.data)
        
        # View all campaigns
        response = self.app.get('/dashboard/admin')
        self.assertIn(b'Test Campaign', response.data)

class PerformanceTestCase(CharityHubTestCase):
    """Performance-related tests"""
    
    def test_multiple_donations_performance(self):
        """Test performance with multiple donations"""
        with self.app.session_transaction() as sess:
            sess['user_id'] = 3
            sess['role'] = 'donor'
        
        # Simulate multiple donations
        for i in range(10):
            response = self.app.post(f'/donate/{1 if i % 2 == 0 else 2}', data={
                'amount': 10.0 * (i + 1)
            }, follow_redirects=True)
            self.assertEqual(response.status_code, 200)
        
        # Check history still loads quickly
        response = self.app.get('/history')
        self.assertEqual(response.status_code, 200)

if __name__ == '__main__':
    unittest.main()