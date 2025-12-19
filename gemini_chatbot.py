import google.generativeai as genai
import sqlite3
import os
from datetime import datetime

class GeminiCharityChatbot:
    def __init__(self, api_key, db_path="database/charityhub.db"):
        self.db_path = db_path
        self.api_key = api_key
        self.setup_gemini()
        self.context_data = self.build_context_from_database()
    
    def setup_gemini(self):
        """Configure Gemini API"""
        try:
            genai.configure(api_key=self.api_key)
            self.model = genai.GenerativeModel('gemini-2.5-flash')  # Use flash for faster responses
            print("Gemini configured successfully!")
        except Exception as e:
            print(f"Error setting up Gemini: {e}")
            self.model = None
    
    def build_context_from_database(self):
        """Extract all relevant data from database and format as context"""
        if not os.path.exists(self.db_path):
            return "Database not available."
            
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        
        context_parts = []
        
        try:
            # 1. Campaigns Data
            campaigns = conn.execute('''
                SELECT c.*, u.name as charity_name 
                FROM campaigns c 
                JOIN users u ON c.charity_id = u.id
            ''').fetchall()
            
            context_parts.append("=== CAMPAIGNS DATA ===")
            context_parts.append(f"Total campaigns: {len(campaigns)}")
            
            active_campaigns = [c for c in campaigns if c['status'] == 'active']
            completed_campaigns = [c for c in campaigns if c['status'] == 'completed']
            emergency_campaigns = [c for c in campaigns if c['is_emergency'] == 1]
            
            context_parts.append(f"Active campaigns: {len(active_campaigns)}")
            context_parts.append(f"Completed campaigns: {len(completed_campaigns)}")
            context_parts.append(f"Emergency campaigns: {len(emergency_campaigns)}")
            
            for campaign in campaigns[:5]:  # Show first 5 campaigns
                progress = (campaign['raised_amount'] / campaign['goal_amount']) * 100 if campaign['goal_amount'] > 0 else 0
                context_parts.append(
                    f"Campaign: {campaign['title']} | "
                    f"Charity: {campaign['charity_name']} | "
                    f"Goal: ₹{campaign['goal_amount']:.2f} | "
                    f"Raised: ₹{campaign['raised_amount']:.2f} | "
                    f"Progress: {progress:.1f}% | "
                    f"Status: {campaign['status']}"
                )
            
            # 2. Charities Data
            charities = conn.execute(
                "SELECT name, email, status, created_at FROM users WHERE role='charity'"
            ).fetchall()
            
            context_parts.append("\n=== CHARITIES DATA ===")
            context_parts.append(f"Total charities: {len(charities)}")
            
            active_charities = [c for c in charities if c['status'] == 'active']
            pending_charities = [c for c in charities if c['status'] == 'pending']
            
            context_parts.append(f"Active charities: {len(active_charities)}")
            context_parts.append(f"Pending charities: {len(pending_charities)}")
            
            # 3. Users Data
            users = conn.execute(
                "SELECT role, COUNT(*) as count FROM users WHERE role != 'admin' GROUP BY role"
            ).fetchall()
            
            context_parts.append("\n=== USERS DATA ===")
            total_users = 0
            for user in users:
                context_parts.append(f"{user['role'].title()}s: {user['count']}")
                total_users += user['count']
            context_parts.append(f"Total users (excluding admin): {total_users}")
            
            # 4. Donations Data
            total_donations_result = conn.execute(
                "SELECT SUM(amount) as total FROM donations"
            ).fetchone()
            total_donations = total_donations_result['total'] if total_donations_result and total_donations_result['total'] else 0
            
            context_parts.append(f"\n=== DONATIONS DATA ===")
            context_parts.append(f"Total donations: ₹{total_donations:.2f}")
            
            # Recent donations
            recent_donations = conn.execute('''
                SELECT d.amount, u.name as donor_name, c.title as campaign_title
                FROM donations d
                JOIN users u ON d.donor_id = u.id
                JOIN campaigns c ON d.campaign_id = c.id
                ORDER BY d.donated_at DESC LIMIT 5
            ''').fetchall()
            
            context_parts.append(f"Recent donations count: {len(recent_donations)}")
            
        except Exception as e:
            print(f"Error building context: {e}")
            context_parts.append(f"Error loading database: {str(e)}")
        finally:
            conn.close()
        
        return "\n".join(context_parts)
    
    def get_response(self, question, user_role=None):
        """Get response from Gemini using database context"""
        try:
            if self.model is None:
                return self.get_fallback_response(question)
            
            # Create the prompt with context
            prompt = f"""
            You are a helpful assistant for CharityHub platform. Use the following database information to answer questions accurately:

            CURRENT DATABASE INFORMATION:
            {self.context_data}

            USER QUESTION: {question}

            INSTRUCTIONS:
            1. Answer based ONLY on the database information provided above
            2. Be precise with numbers and facts
            3. Format currency in Indian Rupees (₹)
            4. Keep responses clear and concise
            5. If you cannot find the exact information, say what information you do have

            ANSWER:
            """
            
            response = self.model.generate_content(prompt)
            
            return {
                "answer": response.text,
                "sources": ["database_context"],
                "confidence": "high",
                "context_used": True
            }
            
        except Exception as e:
            print(f"Gemini API error: {e}")
            return self.get_fallback_response(question)
    
    def get_fallback_response(self, question):
        """Fallback response if Gemini fails"""
        # Try to answer from context data without AI
        question_lower = question.lower()
        
        if 'user' in question_lower and 'how many' in question_lower:
            # Extract user count from context
            if 'total users' in self.context_data:
                for line in self.context_data.split('\n'):
                    if 'total users' in line.lower():
                        return {
                            "answer": f"Based on the database: {line}",
                            "sources": ["database_context"],
                            "confidence": "medium",
                            "context_used": True
                        }
        
        elif 'campaign' in question_lower:
            if 'total campaigns' in self.context_data:
                for line in self.context_data.split('\n'):
                    if 'total campaigns' in line.lower():
                        return {
                            "answer": f"Based on the database: {line}",
                            "sources": ["database_context"],
                            "confidence": "medium",
                            "context_used": True
                        }
        
        elif 'donation' in question_lower:
            if 'total donations' in self.context_data:
                for line in self.context_data.split('\n'):
                    if 'total donations' in line.lower():
                        return {
                            "answer": f"Based on the database: {line}",
                            "sources": ["database_context"],
                            "confidence": "medium",
                            "context_used": True
                        }
        
        return {
            "answer": "I'm currently having trouble accessing the AI service. However, I can tell you that the dashboard shows real-time statistics including total users, campaigns, and donations. Please check the dashboard cards for current numbers.",
            "sources": [],
            "confidence": "low",
            "context_used": False
        }
    
    def refresh_context(self):
        """Refresh the database context"""
        self.context_data = self.build_context_from_database()
        print("Database context refreshed!")

# Global instance
gemini_chatbot = None

def init_gemini_chatbot(api_key):
    global gemini_chatbot
    if gemini_chatbot is None:
        gemini_chatbot = GeminiCharityChatbot(api_key)
    return gemini_chatbot