from flask import Flask, render_template, request, redirect, session, send_from_directory, flash, jsonify, send_file
from flask_mail import Mail, Message
import sqlite3
import hashlib
from datetime import datetime
import random
import os
from werkzeug.utils import secure_filename
import stripe
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
import io
import json
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# AI/ML Imports
import pandas as pd
from sklearn.metrics.pairwise import cosine_similarity
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.ensemble import IsolationForest, RandomForestClassifier
from sklearn.preprocessing import StandardScaler
from sklearn.model_selection import train_test_split
from sklearn.linear_model import LinearRegression
import numpy as np
import joblib
import unittest
import tempfile
import sys
from datetime import timedelta

# Gemini Chatbot Import
try:
    from gemini_chatbot import init_gemini_chatbot
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
    gemini_bot = init_gemini_chatbot(GEMINI_API_KEY)
    print("Gemini chatbot initialized successfully!")
except Exception as e:
    print(f"Failed to initialize Gemini chatbot: {e}")
    gemini_bot = None

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", "dev-secret-key-change-in-production")
DB_PATH = os.getenv("DATABASE_PATH", "database/charityhub.db")
UPLOAD_FOLDER = "uploads"
THUMBNAIL_FOLDER = "thumbnails"

if not os.path.exists(UPLOAD_FOLDER):
    os.makedirs(UPLOAD_FOLDER)
    
if not os.path.exists(THUMBNAIL_FOLDER):
    os.makedirs(THUMBNAIL_FOLDER)

# Stripe configuration
stripe.api_key = os.getenv("STRIPE_SECRET_KEY")
STRIPE_PUBLISHABLE_KEY = os.getenv("STRIPE_PUBLISHABLE_KEY")

# Email configuration
app.config['MAIL_SERVER'] = os.getenv("MAIL_SERVER", "smtp.gmail.com")
app.config['MAIL_PORT'] = int(os.getenv("MAIL_PORT", 587))
app.config['MAIL_USE_TLS'] = os.getenv("MAIL_USE_TLS", "True") == "True"
app.config['MAIL_USERNAME'] = os.getenv("MAIL_USERNAME")
app.config['MAIL_PASSWORD'] = os.getenv("MAIL_PASSWORD")
app.config['MAIL_DEFAULT_SENDER'] = os.getenv("MAIL_DEFAULT_SENDER")

mail = Mail(app)

def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    """Initialize database with required tables"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Ensure users table exists (minimal schema checks to avoid runtime errors)
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='users'")
    if not cursor.fetchone():
        cursor.execute('''
            CREATE TABLE users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT,
                email TEXT UNIQUE,
                password_hash TEXT,
                role TEXT,
                status TEXT,
                created_at TEXT
            )
        ''')
        conn.commit()

    # Ensure campaigns table exists (minimal schema)
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='campaigns'")
    if not cursor.fetchone():
        cursor.execute('''
            CREATE TABLE campaigns (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                charity_id INTEGER,
                title TEXT,
                description TEXT,
                category TEXT,
                goal_amount REAL DEFAULT 0,
                raised_amount REAL DEFAULT 0,
                status TEXT DEFAULT 'active',
                created_at TEXT,
                deadline TEXT,
                FOREIGN KEY (charity_id) REFERENCES users (id)
            )
        ''')
        conn.commit()

    # Ensure donations table exists (minimal schema)
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='donations'")
    if not cursor.fetchone():
        cursor.execute('''
            CREATE TABLE donations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                donor_id INTEGER,
                campaign_id INTEGER,
                amount REAL,
                donated_at TEXT,
                payment_id TEXT,
                FOREIGN KEY (donor_id) REFERENCES users (id),
                FOREIGN KEY (campaign_id) REFERENCES campaigns (id)
            )
        ''')
        conn.commit()

    # Check / create campaign_likes table
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='campaign_likes'")
    if not cursor.fetchone():
        cursor.execute('''
            CREATE TABLE campaign_likes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                campaign_id INTEGER NOT NULL,
                donor_id INTEGER NOT NULL,
                liked_at TEXT,
                UNIQUE(campaign_id, donor_id),
                FOREIGN KEY (campaign_id) REFERENCES campaigns (id),
                FOREIGN KEY (donor_id) REFERENCES users (id)
            )
        ''')
        conn.commit()

    conn.close()

# Initialize database on startup
init_db()

ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif'}

def allowed_file(filename):
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

# AI/ML Models Implementation
class DonationRecommender:
    def __init__(self):
        self.vectorizer = TfidfVectorizer(stop_words='english', max_features=1000)
        self.user_preferences = {}
        self.is_trained = False
        
    def train_recommender(self, donations_data, campaigns_data):
        """Train recommendation model based on user donation history"""
        try:
            if not campaigns_data:
                return
                
            # Combine campaign features
            campaign_features = []
            self.campaign_ids = []
            
            for campaign in campaigns_data:
                features = f"{campaign['category']} {campaign['title']} {campaign['description']}"
                campaign_features.append(features)
                self.campaign_ids.append(campaign['id'])
            
            # Create TF-IDF matrix for campaigns
            if campaign_features:
                self.tfidf_matrix = self.vectorizer.fit_transform(campaign_features)
                self.is_trained = True
                
        except Exception as e:
            print(f"Error training recommender: {e}")

    def get_recommendations(self, user_id, top_n=5):
        """Get campaign recommendations for a user"""
        if not self.is_trained:
            return []
            
        try:
            conn = get_db_connection()
            
            # Get user's donation history
            user_donations = conn.execute('''
                SELECT c.* FROM donations d 
                JOIN campaigns c ON d.campaign_id = c.id 
                WHERE d.donor_id = ? AND c.status = 'active'
            ''', (user_id,)).fetchall()
            
            if not user_donations:
                # If no donation history, return popular campaigns
                popular_campaigns = conn.execute('''
                    SELECT c.* FROM campaigns c 
                    LEFT JOIN donations d ON c.id = d.campaign_id 
                    WHERE c.status = 'active'
                    GROUP BY c.id 
                    ORDER BY COUNT(d.id) DESC 
                    LIMIT ?
                ''', (top_n,)).fetchall()
                conn.close()
                return popular_campaigns
            
            # Calculate user preference vector
            user_campaign_ids = [d['id'] for d in user_donations]
            user_indices = [self.campaign_ids.index(cid) for cid in user_campaign_ids if cid in self.campaign_ids]
            
            if not user_indices:
                conn.close()
                return []
                
            user_profile = np.mean(self.tfidf_matrix[user_indices], axis=0)
            
            # Calculate similarity with all campaigns
            similarity_scores = cosine_similarity(user_profile, self.tfidf_matrix).flatten()
            
            # Get top recommendations (excluding already donated campaigns)
            campaign_scores = list(zip(self.campaign_ids, similarity_scores))
            campaign_scores.sort(key=lambda x: x[1], reverse=True)
            
            recommended_ids = [cid for cid, score in campaign_scores if cid not in user_campaign_ids][:top_n]
            
            if not recommended_ids:
                conn.close()
                return []
                
            # Create placeholders for SQL query
            placeholders = ','.join('?' * len(recommended_ids))
            recommended_campaigns = conn.execute(f'''
                SELECT c.*, u.name as charity_name 
                FROM campaigns c 
                JOIN users u ON c.charity_id = u.id 
                WHERE c.id IN ({placeholders}) AND c.status = 'active'
            ''', recommended_ids).fetchall()
            
            conn.close()
            return recommended_campaigns
            
        except Exception as e:
            print(f"Error getting recommendations: {e}")
            return []

class FraudDetector:
    def __init__(self):
        self.model = IsolationForest(contamination=0.01, random_state=42)
        self.scaler = StandardScaler()
        self.is_trained = False
        
    def extract_features(self, donation_data):
        """Extract features for fraud detection"""
        try:
            features = [
                donation_data['amount'],
                donation_data.get('time_since_last_donation', 24),  # Default 24 hours
                donation_data.get('donation_count', 1),
                donation_data.get('avg_donation_amount', donation_data['amount']),
                1 if donation_data['amount'] > 10000 else 0,  # Large amount flag
                donation_data.get('is_emergency', 0),
            ]
            return np.array(features).reshape(1, -1)
        except Exception as e:
            print(f"Error extracting features: {e}")
            return np.array([[0, 24, 1, 100, 0, 0]])
    
    def train_model(self, historical_donations):
        """Train fraud detection model"""
        try:
            features = []
            for donation in historical_donations:
                feature_vector = self.extract_features(donation)
                features.append(feature_vector.flatten())
            
            if len(features) > 10:  # Only train if we have enough data
                features = np.array(features)
                features_scaled = self.scaler.fit_transform(features)
                self.model.fit(features_scaled)
                self.is_trained = True
                
                # Save model
                joblib.dump({'model': self.model, 'scaler': self.scaler}, 'fraud_detector.pkl')
                
        except Exception as e:
            print(f"Error training fraud model: {e}")
    
    def predict_fraud(self, donation_data):
        """Predict if donation is fraudulent"""
        if not self.is_trained:
            return False  # Default to not fraud if model not trained
            
        try:
            features = self.extract_features(donation_data)
            features_scaled = self.scaler.transform(features)
            prediction = self.model.predict(features_scaled)
            
            return prediction[0] == -1  # -1 indicates anomaly/fraud
        except:
            return False
    
    def load_model(self):
        """Load trained model"""
        try:
            loaded = joblib.load('fraud_detector.pkl')
            self.model = loaded['model']
            self.scaler = loaded['scaler']
            self.is_trained = True
        except:
            self.is_trained = False

class SuccessPredictor:
    def __init__(self):
        self.model = RandomForestClassifier(n_estimators=50, random_state=42)
        self.is_trained = False
        
    def prepare_campaign_features(self, campaign_data):
        """Prepare features for success prediction"""
        try:
            features = [
                campaign_data['goal_amount'],
                len(campaign_data['description']),  # Description length
                1 if campaign_data['is_emergency'] else 0,
                campaign_data.get('charity_rating', 4.0),
                campaign_data.get('days_active', 30),
                campaign_data.get('social_shares', 0)
            ]
            return np.array(features).reshape(1, -1)
        except:
            return np.array([[10000, 100, 0, 4.0, 30, 0]])
    
    def train_model(self, historical_campaigns):
        """Train success prediction model"""
        try:
            X = []
            y = []
            
            for campaign in historical_campaigns:
                features = self.prepare_campaign_features(campaign)
                X.append(features.flatten())
                # Consider campaign successful if it reached 80% of goal
                success = 1 if campaign['raised_amount'] >= campaign['goal_amount'] * 0.8 else 0
                y.append(success)
            
            if len(X) > 10:  # Only train if we have enough data
                X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42)
                self.model.fit(X_train, y_train)
                self.is_trained = True
                
                accuracy = self.model.score(X_test, y_test)
                print(f"Success predictor trained with accuracy: {accuracy:.2f}")
                
        except Exception as e:
            print(f"Error training success predictor: {e}")
    
    def predict_success_probability(self, campaign_data):
        """Predict probability of campaign success"""
        if not self.is_trained:
            return 0.5  # Default probability
            
        try:
            features = self.prepare_campaign_features(campaign_data)
            probability = self.model.predict_proba(features)[0][1]
            return round(probability * 100, 2)
        except:
            return 50.0

# Initialize AI models
recommender = DonationRecommender()
fraud_detector = FraudDetector()
success_predictor = SuccessPredictor()

# ------------------- PDF Receipt Generation and Emailing -------------------
def generate_receipt(donation_data):
    """Generate a PDF receipt for a donation"""
    buffer = io.BytesIO()
    p = canvas.Canvas(buffer, pagesize=letter)
    width, height = letter
    
    # Add header
    p.setFont("Helvetica-Bold", 16)
    p.drawString(1*inch, height-1*inch, "CharityHub - Donation Receipt")
    p.line(1*inch, height-1.1*inch, 7.5*inch, height-1.1*inch)
    
    # Add donation details
    p.setFont("Helvetica", 12)
    y_position = height - 1.5*inch
    
    details = [
        f"Receipt Number: {donation_data['receipt_number']}",
        f"Date: {donation_data['donation_date']}",
        f"Donor Name: {donation_data['donor_name']}",
        f"Donor Email: {donation_data['donor_email']}",
        f"Campaign: {donation_data['campaign_title']}",
        f"Charity: {donation_data['charity_name']}",
        f"Amount: ₹{donation_data['amount']:.2f}",
        f"Payment Method: Credit/Debit Card",
        f"Payment ID: {donation_data['payment_id']}",
        f"Status: Paid"
    ]
    
    for line in details:
        p.drawString(1*inch, y_position, line)
        y_position -= 0.25*inch
    
    # Add thank you message
    p.setFont("Helvetica-Bold", 12)
    p.drawString(1*inch, y_position - 0.5*inch, "Thank you for your generous donation!")
    p.drawString(1*inch, y_position - 0.75*inch, "Your contribution makes a difference.")
    
    # Add footer
    p.setFont("Helvetica-Oblique", 10)
    p.drawString(1*inch, 0.5*inch, "This is an official receipt for tax purposes.")
    p.drawString(1*inch, 0.25*inch, "CharityHub - Making the world a better place, one donation at a time.")
    
    p.save()
    buffer.seek(0)
    return buffer

def send_donation_receipt_email(donor_email, donor_name, amount, campaign_title, receipt_pdf):
    """Send donation receipt via email"""
    try:
        msg = Message(
            subject='Your CharityHub Donation Receipt',
            recipients=[donor_email],
            body=f'''Hello {donor_name},

Thank you for your generous donation of ₹{amount:.2f} to the campaign "{campaign_title}".

Your donation receipt is attached to this email. This receipt can be used for tax purposes.

We greatly appreciate your support in making a difference.

Sincerely,
The CharityHub Team
'''
        )
        
        # Attach the PDF receipt
        msg.attach(
            f"donation_receipt_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf",
            "application/pdf",
            receipt_pdf.read()
        )
        
        mail.send(msg)
        return True
    except Exception as e:
        print(f"Error sending receipt email: {e}")
        return False

def send_emergency_campaign_emails(campaign_id, title, description, goal_amount, deadline):
    """Send emergency campaign notification to all donors"""
    try:
        conn = get_db_connection()
        
        # Get charity info
        charity = conn.execute(
            "SELECT name FROM users WHERE id = ?", 
            (session["user_id"],)
        ).fetchone()
        
        # Get all donor emails
        donors = conn.execute(
            "SELECT DISTINCT email, name FROM users WHERE role = 'donor' AND status = 'active'"
        ).fetchall()
        
        conn.close()
        
        charity_name = charity['name'] if charity else "A Charity"
        
        for donor in donors:
            try:
                msg = Message(
                    subject=f'🚨 URGENT: Emergency Campaign - {title}',
                    recipients=[donor['email']],
                    html=f'''
                    <html>
                    <body>
                        <h2>🚨 Emergency Campaign Alert</h2>
                        <p>Hello {donor['name']},</p>
                        
                        <p><strong>{charity_name}</strong> has just launched an emergency campaign that needs your immediate support!</p>
                        
                        <div style="background-color: #fff3cd; border-left: 4px solid #ffc107; padding: 15px; margin: 20px 0;">
                            <h3 style="margin-top: 0; color: #856404;">{title}</h3>
                            <p><strong>Goal Amount:</strong> ₹{goal_amount:,.2f}</p>
                            <p><strong>Deadline:</strong> {deadline if deadline else 'ASAP'}</p>
                            <p>{description}</p>
                        </div>
                        
                        <p>This is an urgent situation that requires immediate funding. Your timely donation can make a significant difference.</p>
                        
                        <a href="{request.host_url}campaigns" style="background-color: #dc3545; color: white; padding: 12px 24px; text-decoration: none; border-radius: 5px; display: inline-block; margin: 10px 0;">
                            🚨 Donate Now
                        </a>
                        
                        <p style="color: #666; font-size: 12px; margin-top: 20px;">
                            You are receiving this email because you are a registered donor on CharityHub. 
                            Thank you for being ready to help in emergencies!
                        </p>
                    </body>
                    </html>
                    '''
                )
                mail.send(msg)
                print(f"Emergency email sent to {donor['email']}")
                
            except Exception as e:
                print(f"Failed to send email to {donor['email']}: {e}")
                continue
                
        return True
        
    except Exception as e:
        print(f"Error sending emergency emails: {e}")
        return False

# ------------------- Home/Login -------------------
@app.route("/")
def home():
    return redirect("/login")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form["email"]
        password = request.form["password"]
        password_hash = hashlib.sha256(password.encode()).hexdigest()

        conn = get_db_connection()
        user = conn.execute(
            "SELECT * FROM users WHERE email=? AND password_hash=?", 
            (email, password_hash)
        ).fetchone()
        conn.close()

        if user:
            session["user_id"] = user["id"]
            session["name"] = user["name"]
            session["role"] = user["role"]
            session["email"] = user["email"]
            session["status"] = user["status"]
            
            # For charity users with pending status, redirect to pending approval page
            if user["role"] == "charity" and user["status"] != "active":
                return redirect("/pending_approval")
                
            if user["role"] == "admin":
                return redirect("/dashboard/admin")
            elif user["role"] == "charity":
                return redirect("/dashboard/charity")
            else:
                return redirect("/dashboard/user")
        else:
            return "Invalid credentials", 401

    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    return redirect("/login")

# ------------------- Registration/OTP -------------------
otp_store = {}

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form["name"]
        email = request.form["email"]
        password = request.form["password"]
        role = request.form["role"]

        password_hash = hashlib.sha256(password.encode()).hexdigest()
        now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")

        # Only charities need to upload PDF
        document_path = None
        if role == "charity":
            if "document" not in request.files:
                return "Please upload a PDF document", 400

            file = request.files["document"]
            if file.filename == "":
                return "Please select a file", 400
                
            if file and file.filename.lower().endswith(".pdf"):
                filename = secure_filename(file.filename)
                filepath = os.path.join(UPLOAD_FOLDER, filename)
                file.save(filepath)
                document_path = filename
            else:
                return "Invalid file type. Only PDF allowed", 400

        conn = get_db_connection()
        existing_user = conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        conn.close()
        if existing_user:
            return "Email already registered!", 400

        # Generate OTP
        otp = str(random.randint(100000, 999999))
        otp_store[email] = {
            "otp": otp,
            "name": name,
            "password_hash": password_hash,
            "role": role,
            "created_at": now,
            "document_path": document_path
        }

        # Send OTP via email
        try:
            msg = Message(
                subject='Your CharityHub Verification OTP',
                recipients=[email],
                body=f'Hello {name},\n\nYour OTP for CharityHub registration is: {otp}\n\nThis OTP will expire in 10 minutes.\n\nThank you for joining CharityHub!'
            )
            mail.send(msg)
            # Redirect to OTP verification page instead of returning a message
            return redirect(f"/verify_otp/{email}")
        except Exception as e:
            print(f"Error sending email: {e}")
            return "Error sending OTP email. Please try again later.", 500

    return render_template("register.html")

@app.route("/verify_otp/<email>", methods=["GET", "POST"])
def verify_otp(email):
    if email not in otp_store:
        return render_template("verify_otp.html", email=email, error="No OTP found for this email or OTP has expired. Please register again.")
    
    if request.method == "POST":
        entered_otp = request.form["otp"]
        if entered_otp == otp_store[email]["otp"]:
            data = otp_store.pop(email)
            status = "active" if data["role"] == "donor" else "pending"

            conn = get_db_connection()
            conn.execute('''
                INSERT INTO users (name, email, password_hash, role, status, created_at, document_path)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            ''', (
                data["name"], email, data["password_hash"], data["role"],
                status, data["created_at"], data["document_path"]
            ))
            conn.commit()
            conn.close()
            
            # Show success page with appropriate message
            return render_template("registration_success.html", 
                                 role=data["role"],
                                 name=data["name"],
                                 email=email)
        else:
            return render_template("verify_otp.html", email=email, error="Invalid OTP! Please try again.")
    
    return render_template("verify_otp.html", email=email)

@app.route("/thumbnails/<filename>")
def thumbnail_file(filename):
    return send_from_directory(THUMBNAIL_FOLDER, filename)

# ------------------- Admin Dashboard -------------------
@app.route("/dashboard/admin")
def admin_dashboard():
    if "role" not in session or session["role"] != "admin":
        return "Unauthorized", 403

    conn = get_db_connection()
    
    # Calculate total donations
    total_donations_result = conn.execute(
        "SELECT SUM(amount) FROM donations"
    ).fetchone()
    total_donations = total_donations_result[0] if total_donations_result and total_donations_result[0] is not None else 0
    
    # Count pending charities
    pending_charities = conn.execute(
        "SELECT * FROM users WHERE role='charity' AND status='pending'"
    ).fetchall()
    
    # Count active campaigns
    active_campaigns_result = conn.execute(
        "SELECT COUNT(*) FROM campaigns WHERE status='active'"
    ).fetchone()
    active_campaigns_count = active_campaigns_result[0] if active_campaigns_result and active_campaigns_result[0] is not None else 0
    
    # Count total users (excluding admin)
    total_users_result = conn.execute(
        "SELECT COUNT(*) FROM users WHERE role != 'admin'"
    ).fetchone()
    total_users = total_users_result[0] if total_users_result and total_users_result[0] is not None else 0
    
    # Get all charities
    charities = conn.execute(
        "SELECT * FROM users WHERE role='charity'"
    ).fetchall()
    
    # Get all campaigns
    campaigns = conn.execute('''
        SELECT c.*, u.name as charity_name 
        FROM campaigns c 
        JOIN users u ON c.charity_id = u.id
    ''').fetchall()
    
    # Get all donations with donor and campaign info
    donations = conn.execute('''
        SELECT d.*, u.name as donor_name, c.title as campaign_title
        FROM donations d
        JOIN users u ON d.donor_id = u.id
        JOIN campaigns c ON d.campaign_id = c.id
        ORDER BY d.donated_at DESC
    ''').fetchall()
    
    # Calculate donation trends (last 7 days)
    import datetime
    
    end_date = datetime.datetime.now()
    start_date = end_date - datetime.timedelta(days=7)
    
    donation_trends = conn.execute('''
        SELECT DATE(donated_at) as date, SUM(amount) as total
        FROM donations 
        WHERE donated_at BETWEEN ? AND ?
        GROUP BY DATE(donated_at)
        ORDER BY date
    ''', (start_date, end_date)).fetchall()
    
    # Format for chart - ensure we have data even if empty
    dates = []
    amounts = []
    
    # Generate all dates in the range to ensure we have continuous data
    current_date = start_date
    while current_date <= end_date:
        date_str = current_date.strftime('%Y-%m-%d')
        # Find if we have data for this date
        amount = 0
        for trend in donation_trends:
            if trend['date'] == date_str:
                amount = float(trend['total'] if trend['total'] else 0)
                break
        
        dates.append(current_date.strftime('%b %d'))
        amounts.append(amount)
        current_date += datetime.timedelta(days=1)
    
    # Get campaign category distribution
    category_distribution = conn.execute('''
        SELECT category, COUNT(*) as count
        FROM campaigns 
        GROUP BY category
    ''').fetchall()
    
    categories = []
    category_counts = []
    for cat in category_distribution:
        categories.append(cat['category'])
        category_counts.append(cat['count'])
    
    # If no category data, create empty arrays
    if not categories:
        categories = ['No categories']
        category_counts = [0]

    all_users = conn.execute(
        "SELECT * FROM users WHERE role != 'admin' ORDER BY created_at DESC"
    ).fetchall()
    
    conn.close()

    return render_template("dashboard_admin.html", 
                          total_donations=total_donations,
                          active_campaigns_count=active_campaigns_count,
                          total_users=total_users,
                          pending_charities=pending_charities,
                          charities=charities,
                          campaigns=campaigns,
                          donations=donations,
                          donation_dates=dates,
                          donation_amounts=amounts,
                          categories=categories,
                          category_counts=category_counts,
                          all_users=all_users)
    
@app.route("/approve_charity/<int:charity_id>", methods=["POST"])
def approve_charity(charity_id):
    if "role" not in session or session["role"] != "admin":
        return "Unauthorized", 403

    conn = get_db_connection()
    conn.execute(
        "UPDATE users SET status='active' WHERE id=? AND role='charity'", (charity_id,)
    )
    conn.commit()
    conn.close()
    return redirect("/dashboard/admin")

@app.route("/reject_charity/<int:charity_id>", methods=["POST"])
def reject_charity(charity_id):
    if "role" not in session or session["role"] != "admin":
        return "Unauthorized", 403

    conn = get_db_connection()
    conn.execute(
        "DELETE FROM users WHERE id=? AND role='charity'", (charity_id,)
    )
    conn.commit()
    conn.close()
    return redirect("/dashboard/admin")

# ------------------- Charity Dashboard -------------------
@app.route("/dashboard/charity")
def dashboard_charity():
    if "user_id" not in session or session.get("role") != "charity":
        return redirect("/login")
    
    charity_id = session["user_id"]
    conn = get_db_connection()
    
    # Check if charity is approved
    user = conn.execute(
        "SELECT status FROM users WHERE id = ?", 
        (charity_id,)
    ).fetchone()
    
    if user["status"] != "active":
        conn.close()
        return render_template("pending_approval.html")
    
    # Get charity's campaigns with like counts
    campaigns = conn.execute("""
        SELECT c.*,
               COUNT(cl.id) as like_count
        FROM campaigns c
        LEFT JOIN campaign_likes cl ON c.id = cl.campaign_id
        WHERE c.charity_id = ?
        GROUP BY c.id
        ORDER BY c.created_at DESC
    """, (charity_id,)).fetchall()
    
    # Get donations for charity's campaigns
    donations = conn.execute('''
        SELECT d.*, u.name as donor_name, c.title as campaign_title
        FROM donations d
        JOIN users u ON d.donor_id = u.id
        JOIN campaigns c ON d.campaign_id = c.id
        WHERE c.charity_id = ?
        ORDER BY d.donated_at DESC
    ''', (charity_id,)).fetchall()
    
    # Create combined recent activity (donations + campaign creations)
    recent_activities = []
    
    # Add donations to activities
    for donation in donations[:5]:  # Limit to 5 most recent donations
        recent_activities.append({
            'type': 'donation',
            'icon': 'donate',
            'message': f"Received ₹{donation['amount']:.2f} from {donation['donor_name']}",
            'campaign': donation['campaign_title'],
            'time': donation['donated_at'],
            'amount': donation['amount']
        })
    
    # Add campaign creations to activities (last 3 campaigns)
    for campaign in campaigns[:3]:
        recent_activities.append({
            'type': 'campaign',
            'icon': 'plus-circle',
            'message': f'Created campaign "{campaign["title"]}"',
            'campaign': campaign['title'],
            'time': campaign['created_at'],
            'amount': None
        })
    
    # Sort activities by time (most recent first) and limit to 6 items
    recent_activities.sort(key=lambda x: x['time'], reverse=True)
    recent_activities = recent_activities[:6]
    
    # Get recent campaigns for the campaigns table (last 3)
    recent_campaigns = campaigns[:3]
    
    # Calculate statistics
    total_donations_result = conn.execute(
        "SELECT SUM(amount) FROM donations d JOIN campaigns c ON d.campaign_id = c.id WHERE c.charity_id = ?",
        (charity_id,)
    ).fetchone()
    total_donations = total_donations_result[0] if total_donations_result and total_donations_result[0] is not None else 0
    
    active_campaigns_result = conn.execute(
        "SELECT COUNT(*) FROM campaigns WHERE charity_id = ? AND status = 'active'",
        (charity_id,)
    ).fetchone()
    active_campaigns_count = active_campaigns_result[0] if active_campaigns_result else 0
    
    completed_campaigns_result = conn.execute(
        "SELECT COUNT(*) FROM campaigns WHERE charity_id = ? AND status = 'completed'",
        (charity_id,)
    ).fetchone()
    completed_campaigns_count = completed_campaigns_result[0] if completed_campaigns_result else 0
    
    total_supporters_result = conn.execute(
        "SELECT COUNT(DISTINCT donor_id) FROM donations d JOIN campaigns c ON d.campaign_id = c.id WHERE c.charity_id = ?",
        (charity_id,)
    ).fetchone()
    total_supporters = total_supporters_result[0] if total_supporters_result else 0
    
    conn.close()

    # Convert sqlite.Row to dict for template compatibility
    campaigns_list = []
    for c in campaigns:
        campaigns_list.append({k: c[k] for k in c.keys()})

    return render_template("dashboard_charity.html", 
                          campaigns=campaigns_list, 
                          donations=donations,
                          recent_activities=recent_activities,
                          recent_campaigns=recent_campaigns,
                          total_donations=total_donations,
                          active_campaigns_count=active_campaigns_count,
                          completed_campaigns_count=completed_campaigns_count,
                          total_supporters=total_supporters,
                          donation_growth=12.5,
                          campaign_growth=8.2,
                          completed_growth=75.0,
                          supporter_growth=5.7)

@app.route("/pending_approval")
def pending_approval():
    if "user_id" not in session or session.get("role") != "charity":
        return redirect("/login")
    
    conn = get_db_connection()
    user = conn.execute(
        "SELECT created_at FROM users WHERE id = ?", 
        (session["user_id"],)
    ).fetchone()
    conn.close()
    
    return render_template("pending_approval.html", 
                         created_at=user["created_at"] if user else "Unknown")

@app.route("/create_campaign", methods=["POST"])
def create_campaign():
    if "role" not in session or session["role"] != "charity":
        return "Unauthorized", 403
        
    # Check status directly from database instead of session
    conn = get_db_connection()
    user = conn.execute(
        "SELECT status FROM users WHERE id = ?", 
        (session["user_id"],)
    ).fetchone()
    conn.close()
    
    if user["status"] != "active":
        return "Your account is not yet approved. Please wait for admin approval.", 403

    title = request.form["title"]
    description = request.form["description"]
    category = request.form["category"]
    is_emergency = 1 if "is_emergency" in request.form else 0
    goal_amount = float(request.form["goal_amount"])
    deadline = request.form.get("deadline")
    created_at = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")

    # Handle thumbnail upload
    thumbnail_path = None
    if "thumbnail" in request.files:
        file = request.files["thumbnail"]
        if file and file.filename != "" and allowed_file(file.filename):
            filename = secure_filename(file.filename)
            filepath = os.path.join(THUMBNAIL_FOLDER, filename)
            file.save(filepath)
            thumbnail_path = filename

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('''
        INSERT INTO campaigns (charity_id, title, description, category, is_emergency, thumbnail_path, goal_amount, deadline, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (session["user_id"], title, description, category, is_emergency, thumbnail_path, goal_amount, deadline, created_at))
    
    campaign_id = cursor.lastrowid
    conn.commit()
    
    # If it's an emergency campaign, send emails to all donors
    if is_emergency:
        send_emergency_campaign_emails(campaign_id, title, description, goal_amount, deadline)
    
    conn.close()

    return redirect("/dashboard/charity")

# ------------------- Donor Dashboard -------------------
@app.route("/dashboard/user")
def user_dashboard():
    if "role" not in session or session["role"] != "donor":
        return "Unauthorized", 403

    conn = get_db_connection()
    
    # Get all active campaigns with like counts and user like status
    campaigns = conn.execute('''
        SELECT c.*, u.name as charity_name, 
               COUNT(cl.id) as like_count,
               EXISTS(SELECT 1 FROM campaign_likes cl2 WHERE cl2.campaign_id = c.id AND cl2.donor_id = ?) as user_liked
        FROM campaigns c 
        JOIN users u ON c.charity_id = u.id 
        LEFT JOIN campaign_likes cl ON c.id = cl.campaign_id
        WHERE c.status = 'active'
        GROUP BY c.id
        ORDER BY c.created_at DESC
    ''', (session["user_id"],)).fetchall()
    
    # Get AI recommendations
    recommended_campaigns = []
    if session.get('user_id'):
        try:
            # Train recommender with current data
            all_campaigns = conn.execute('SELECT * FROM campaigns WHERE status = "active"').fetchall()
            all_donations = conn.execute('SELECT * FROM donations').fetchall()
            
            recommender.train_recommender(all_donations, all_campaigns)
            recommended_campaigns = recommender.get_recommendations(session['user_id'], top_n=3)
        except Exception as e:
            print(f"Recommendation error: {e}")
    
    # Get user's donations
    donations = conn.execute('''
        SELECT d.*, c.title as campaign_title, u.name as charity_name
        FROM donations d
        JOIN campaigns c ON d.campaign_id = c.id
        JOIN users u ON c.charity_id = u.id
        WHERE d.donor_id = ?
        ORDER BY d.donated_at DESC
        LIMIT 5
    ''', (session["user_id"],)).fetchall()
    
    conn.close()

    return render_template("dashboard_user.html", 
                          campaigns=campaigns, 
                          donations=donations,
                          recommended_campaigns=recommended_campaigns)

@app.route("/donate/<int:campaign_id>", methods=["POST"])
def donate(campaign_id):
    if "role" not in session or session["role"] != "donor":
        return "Unauthorized", 403

    amount = float(request.form["amount"])
    donated_at = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")

    conn = get_db_connection()
    
    # Add donation
    conn.execute('''
        INSERT INTO donations (donor_id, campaign_id, amount, donated_at)
        VALUES (?, ?, ?, ?)
    ''', (session["user_id"], campaign_id, amount, donated_at))
    
    # Update campaign raised amount
    conn.execute('''
        UPDATE campaigns 
        SET raised_amount = raised_amount + ? 
        WHERE id = ?
    ''', (amount, campaign_id))
    
    # Check if campaign goal is reached
    campaign = conn.execute(
        "SELECT * FROM campaigns WHERE id = ?", 
        (campaign_id,)
    ).fetchone()
    
    if campaign["raised_amount"] >= campaign["goal_amount"]:
        conn.execute(
            "UPDATE campaigns SET status = 'completed' WHERE id = ?", 
            (campaign_id,)
        )
    
    conn.commit()
    conn.close()

    return redirect("/dashboard/user")

# ------------------- Campaign Likes Routes -------------------
@app.route("/api/campaigns/<int:campaign_id>/like", methods=["POST"])
def like_campaign(campaign_id):
    if "user_id" not in session or session.get("role") != "donor":
        return jsonify({"error": "Only donors can like campaigns"}), 403
    try:
        conn = get_db_connection()
        # verify campaign exists
        campaign = conn.execute("SELECT id FROM campaigns WHERE id = ?", (campaign_id,)).fetchone()
        if not campaign:
            conn.close()
            return jsonify({"error": "Campaign not found"}), 404

        existing = conn.execute(
            "SELECT id FROM campaign_likes WHERE campaign_id = ? AND donor_id = ?",
            (campaign_id, session["user_id"])
        ).fetchone()
        if existing:
            conn.close()
            return jsonify({"error": "Campaign already liked"}), 400

        liked_at = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
        conn.execute(
            "INSERT INTO campaign_likes (campaign_id, donor_id, liked_at) VALUES (?, ?, ?)",
            (campaign_id, session["user_id"], liked_at)
        )
        conn.commit()

        like_count = conn.execute(
            "SELECT COUNT(*) as cnt FROM campaign_likes WHERE campaign_id = ?",
            (campaign_id,)
        ).fetchone()["cnt"]
        conn.close()
        return jsonify({"success": True, "like_count": like_count, "liked": True})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/campaigns/<int:campaign_id>/unlike", methods=["POST"])
def unlike_campaign(campaign_id):
    if "user_id" not in session or session.get("role") != "donor":
        return jsonify({"error": "Only donors can unlike campaigns"}), 403
    try:
        conn = get_db_connection()
        conn.execute(
            "DELETE FROM campaign_likes WHERE campaign_id = ? AND donor_id = ?",
            (campaign_id, session["user_id"])
        )
        conn.commit()
        like_count = conn.execute(
            "SELECT COUNT(*) as cnt FROM campaign_likes WHERE campaign_id = ?",
            (campaign_id,)
        ).fetchone()["cnt"]
        conn.close()
        return jsonify({"success": True, "like_count": like_count, "liked": False})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/campaigns/<int:campaign_id>/likes_status", methods=["GET"])
def get_likes_status(campaign_id):
    try:
        conn = get_db_connection()
        like_count = conn.execute(
            "SELECT COUNT(*) as cnt FROM campaign_likes WHERE campaign_id = ?",
            (campaign_id,)
        ).fetchone()["cnt"]

        user_liked = False
        if "user_id" in session and session.get("role") == "donor":
            user_liked = conn.execute(
                "SELECT 1 FROM campaign_likes WHERE campaign_id = ? AND donor_id = ?",
                (campaign_id, session["user_id"])
            ).fetchone() is not None

        conn.close()
        return jsonify({"campaign_id": campaign_id, "like_count": like_count, "user_liked": user_liked})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/campaigns/likes/leaderboard", methods=["GET"])
def get_most_liked_campaigns():
    """Get most liked campaigns"""
    try:
        limit = request.args.get("limit", 10, type=int)
        
        conn = get_db_connection()
        
        most_liked = conn.execute('''
            SELECT c.*, u.name as charity_name, COUNT(cl.id) as like_count
            FROM campaigns c
            LEFT JOIN campaign_likes cl ON c.id = cl.campaign_id
            LEFT JOIN users u ON c.charity_id = u.id
            WHERE c.status = 'active'
            GROUP BY c.id
            ORDER BY like_count DESC
            LIMIT ?
        ''', (limit,)).fetchall()
        
        conn.close()
        
        result = []
        for campaign in most_liked:
            result.append({
                'id': campaign['id'],
                'title': campaign['title'],
                'charity_name': campaign['charity_name'],
                'like_count': campaign['like_count'],
                'raised_amount': campaign['raised_amount'],
                'goal_amount': campaign['goal_amount']
            })
        
        return jsonify({"most_liked_campaigns": result})
        
    except Exception as e:
        print(f"Error getting leaderboard: {e}")
        return jsonify({"error": str(e)}), 500

# ------------------- Stripe Payment Routes -------------------
@app.route("/create_payment_intent/<int:campaign_id>", methods=["POST"])
def create_payment_intent(campaign_id):
    if "role" not in session or session["role"] != "donor":
        return "Unauthorized", 403
    
    try:
        amount = float(request.form["amount"]) * 100  # Convert to cents
        campaign_name = request.form["campaign_name"]
        
        # Fraud detection
        conn = get_db_connection()
        
        # Get user donation history for fraud detection
        user_donations = conn.execute(
            'SELECT * FROM donations WHERE donor_id = ? ORDER BY donated_at DESC LIMIT 10',
            (session['user_id'],)
        ).fetchall()
        
        campaign_data = conn.execute(
            'SELECT is_emergency FROM campaigns WHERE id = ?', 
            (campaign_id,)
        ).fetchone()
        
        conn.close()
        
        # Prepare fraud detection data
        donation_data = {
            'amount': amount / 100,
            'time_since_last_donation': 24,  # Default
            'donation_count': len(user_donations),
            'avg_donation_amount': 0,
            'is_emergency': campaign_data['is_emergency'] if campaign_data else 0
        }
        
        if user_donations:
            last_donation = user_donations[0]
            time_diff = (datetime.utcnow() - datetime.strptime(last_donation['donated_at'], "%Y-%m-%d %H:%M:%S")).total_seconds() / 3600
            donation_data['time_since_last_donation'] = time_diff
            donation_data['avg_donation_amount'] = np.mean([d['amount'] for d in user_donations])
        
        # Train fraud detector if not trained
        if not fraud_detector.is_trained:
            all_donations = []
            for donation in user_donations:
                all_donations.append({
                    'amount': donation['amount'],
                    'time_since_last_donation': 24,
                    'donation_count': 1,
                    'avg_donation_amount': donation['amount'],
                    'is_emergency': 0
                })
            fraud_detector.train_model(all_donations)
        
        is_fraudulent = fraud_detector.predict_fraud(donation_data)
        
        if is_fraudulent:
            return jsonify({'error': 'Transaction flagged for review. Please contact support.'}), 400
        
        # Continue with payment if not fraudulent
        intent = stripe.PaymentIntent.create(
            amount=int(amount),
            currency='inr',
            metadata={
                'campaign_id': campaign_id,
                'donor_id': session["user_id"],
                'campaign_name': campaign_name
            }
        )
        
        return jsonify({
            'clientSecret': intent['client_secret'],
            'publishableKey': STRIPE_PUBLISHABLE_KEY
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 403

@app.route("/payment_success", methods=["POST"])
def payment_success():
    try:
        data = request.get_json()
        payment_intent_id = data['paymentIntentId']
        amount = data['amount'] / 100  # Convert back from cents
        campaign_id = data['campaignId']
        
        # Record the donation in the database
        donated_at = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
        
        conn = get_db_connection()
        
        # Get campaign and donor details for receipt
        campaign = conn.execute(
            "SELECT c.*, u.name as charity_name FROM campaigns c JOIN users u ON c.charity_id = u.id WHERE c.id = ?",
            (campaign_id,)
        ).fetchone()
        
        donor = conn.execute(
            "SELECT name, email FROM users WHERE id = ?",
            (session["user_id"],)
        ).fetchone()
        
        # Add donation with payment_id
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO donations (donor_id, campaign_id, amount, donated_at, payment_id)
            VALUES (?, ?, ?, ?, ?)
        ''', (session["user_id"], campaign_id, amount, donated_at, payment_intent_id))
        
        donation_id = cursor.lastrowid
        
        # Update campaign raised amount
        conn.execute('''
            UPDATE campaigns 
            SET raised_amount = raised_amount + ? 
            WHERE id = ?
        ''', (amount, campaign_id))
        
        # Check if campaign goal is reached
        if campaign["raised_amount"] + amount >= campaign["goal_amount"]:
            conn.execute(
                "UPDATE campaigns SET status = 'completed' WHERE id = ?", 
                (campaign_id,)
            )
        
        conn.commit()
        conn.close()
        
        # Generate receipt
        receipt_data = {
            'receipt_number': f'CH{donation_id:06d}',
            'donation_date': donated_at,
            'donor_name': donor['name'],
            'donor_email': donor['email'],
            'campaign_title': campaign['title'],
            'charity_name': campaign['charity_name'],
            'amount': amount,
            'payment_id': payment_intent_id
        }
        
        receipt_pdf = generate_receipt(receipt_data)
        
        # Send receipt via email
        receipt_pdf_copy = io.BytesIO(receipt_pdf.getvalue())
        email_sent = send_donation_receipt_email(
            donor['email'], donor['name'], amount, campaign['title'], receipt_pdf_copy
        )
        
        # Store receipt in session for download
        session['last_receipt'] = receipt_pdf.getvalue()
        session['last_donation_id'] = donation_id
        
        return jsonify({
            'success': True, 
            'donation_id': donation_id,
            'email_sent': email_sent
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route("/download_receipt/<int:donation_id>")
def download_receipt(donation_id):
    if "role" not in session or session["role"] != "donor":
        return "Unauthorized", 403
    
    # Check if this is the user's most recent donation
    if session.get('last_donation_id') != donation_id:
        return "Receipt not available", 404
    
    receipt_data = session.get('last_receipt')
    if not receipt_data:
        return "Receipt not available", 404
    
    filename = f"charityhub_receipt_{donation_id}.pdf"
    return send_file(
        io.BytesIO(receipt_data),
        as_attachment=True,
        download_name=filename,
        mimetype='application/pdf'
    )

@app.route("/dashboard/profile_details")
def profile_details():
    if "role" not in session or session["role"] != "donor":
        return "Unauthorized", 403

    conn = get_db_connection()
    
    # Get user's donation statistics
    donation_stats = conn.execute('''
        SELECT 
            COUNT(*) as donation_count,
            SUM(amount) as total_donated,
            COUNT(DISTINCT campaign_id) as campaigns_supported,
            MIN(donated_at) as first_donation,
            MAX(donated_at) as last_donation
        FROM donations 
        WHERE donor_id = ?
    ''', (session["user_id"],)).fetchone()
    
    # Get category distribution
    category_distribution = conn.execute('''
        SELECT c.category, COUNT(*) as count, SUM(d.amount) as total
        FROM donations d
        JOIN campaigns c ON d.campaign_id = c.id
        WHERE d.donor_id = ?
        GROUP BY c.category
        ORDER BY total DESC
    ''', (session["user_id"],)).fetchall()
    
    # Get recent donations for activity feed
    recent_donations = conn.execute('''
        SELECT d.*, c.title as campaign_title, c.category, u.name as charity_name
        FROM donations d
        JOIN campaigns c ON d.campaign_id = c.id
        JOIN users u ON c.charity_id = u.id
        WHERE d.donor_id = ?
        ORDER BY d.donated_at DESC
        LIMIT 10
    ''', (session["user_id"],)).fetchall()
    
    # Get monthly donation data for chart
    monthly_donations = conn.execute('''
        SELECT 
            strftime('%Y-%m', donated_at) as month,
            SUM(amount) as total
        FROM donations 
        WHERE donor_id = ?
        GROUP BY strftime('%Y-%m', donated_at)
        ORDER BY month DESC
        LIMIT 12
    ''', (session["user_id"],)).fetchall()
    
    conn.close()

    # Prepare data for templates
    stats = {
        'donation_count': donation_stats['donation_count'] or 0,
        'total_donated': donation_stats['total_donated'] or 0,
        'campaigns_supported': donation_stats['campaigns_supported'] or 0,
        'first_donation': donation_stats['first_donation'],
        'last_donation': donation_stats['last_donation'],
        'member_since': session.get('created_at', '2023-01-01')
    }
    
    # Get preferred category (category with highest donations)
    preferred_category = "None"
    if category_distribution:
        preferred_category = category_distribution[0]['category']
    
    return render_template("profile_details.html", 
                         stats=stats,
                         category_distribution=category_distribution,
                         recent_donations=recent_donations,
                         monthly_donations=monthly_donations,
                         preferred_category=preferred_category)

# ------------------- Serve uploaded PDFs -------------------
@app.route("/uploads/<filename>")
def uploaded_file(filename):
    return send_from_directory(UPLOAD_FOLDER, filename)

# ------------------- Account Settings Route -------------------
@app.route("/account_settings")
def account_settings():
    if "role" not in session or session["role"] != "donor":
        return "Unauthorized", 403

    return render_template("account_settings.html")

@app.route("/contact")
def contact():
    """Innovative cosmic contact page"""
    return render_template("contact.html")

# ------------------- Impact Page -------------------
@app.route("/impact")
def impact():
    conn = get_db_connection()
    
    try:
        # Get dynamic statistics from database
        campaigns_count_result = conn.execute("SELECT COUNT(*) FROM campaigns").fetchone()
        campaigns_count = campaigns_count_result[0] if campaigns_count_result else 0
        
        total_raised_result = conn.execute("SELECT SUM(amount) FROM donations").fetchone()
        total_raised = total_raised_result[0] if total_raised_result and total_raised_result[0] is not None else 0
        
        donors_count_result = conn.execute("SELECT COUNT(DISTINCT donor_id) FROM donations").fetchone()
        donors_count = donors_count_result[0] if donors_count_result else 0
        
        # Calculate success rate (campaigns that reached their goal)
        successful_campaigns_result = conn.execute('''
            SELECT COUNT(*) FROM campaigns 
            WHERE raised_amount >= goal_amount AND goal_amount > 0
        ''').fetchone()
        successful_campaigns = successful_campaigns_result[0] if successful_campaigns_result else 0
        
        success_rate = int((successful_campaigns / campaigns_count * 100)) if campaigns_count > 0 else 89
        
    except Exception as e:
        print(f"Error fetching impact data: {e}")
        # Fallback values if database query fails
        campaigns_count = 5280
        total_raised = 21000000  # 2.1Cr in rupees
        donors_count = 24500
        success_rate = 89
    
    conn.close()

    return render_template("impact.html",
                         campaigns_count=campaigns_count,
                         total_raised=total_raised,
                         donors_count=donors_count,
                         success_rate=success_rate)
    
# ------------------- About Page -------------------
@app.route("/about")
def about():
    return render_template("about.html")

# ------------------- Emergency Campaigns Page -------------------
@app.route("/emergency")
def emergency_campaigns():
    if "role" not in session or session["role"] != "donor":
        return redirect("/login")

    conn = get_db_connection()
    
    # Get only emergency campaigns with like counts
    campaigns = conn.execute('''
        SELECT c.*, u.name as charity_name, 
               COUNT(cl.id) as like_count,
               EXISTS(SELECT 1 FROM campaign_likes cl2 WHERE cl2.campaign_id = c.id AND cl2.donor_id = ?) as user_liked
        FROM campaigns c 
        JOIN users u ON c.charity_id = u.id 
        LEFT JOIN campaign_likes cl ON c.id = cl.campaign_id
        WHERE c.status = 'active' AND c.is_emergency = 1
        GROUP BY c.id
    ''', (session["user_id"],)).fetchall()
    
    conn.close()

    return render_template("emergency.html", 
                          campaigns=campaigns,
                          session=session)

# ------------------- Donation History Page -------------------
@app.route("/history")
def donation_history():
    if "role" not in session or session["role"] != "donor":
        return redirect("/login")

    conn = get_db_connection()
    
    # Get user's donations with campaign and charity details
    donations = conn.execute('''
        SELECT d.*, c.title as campaign_title, u.name as charity_name, c.category
        FROM donations d
        JOIN campaigns c ON d.campaign_id = c.id
        JOIN users u ON c.charity_id = u.id
        WHERE d.donor_id = ?
        ORDER BY d.donated_at DESC
    ''', (session["user_id"],)).fetchall()
    
    # Calculate donation statistics
    total_donated_result = conn.execute(
        "SELECT SUM(amount) FROM donations WHERE donor_id = ?",
        (session["user_id"],)
    ).fetchone()
    total_donated = total_donated_result[0] if total_donated_result and total_donated_result[0] is not None else 0
    
    # Calculate this month's donations
    from datetime import datetime
    start_of_month = datetime.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    monthly_donated_result = conn.execute(
        "SELECT SUM(amount) FROM donations WHERE donor_id = ? AND donated_at >= ?",
        (session["user_id"], start_of_month.strftime("%Y-%m-%d %H:%M:%S"))
    ).fetchone()
    monthly_donated = monthly_donated_result[0] if monthly_donated_result and monthly_donated_result[0] is not None else 0
    
    donation_count_result = conn.execute(
        "SELECT COUNT(*) FROM donations WHERE donor_id = ?",
        (session["user_id"],)
    ).fetchone()
    donation_count = donation_count_result[0] if donation_count_result else 0
    
    conn.close()

    return render_template("history.html",
                         donations=donations,
                         total_donated=total_donated,
                         monthly_donated=monthly_donated,
                         donation_count=donation_count,
                         session=session)

# ------------------- AI Analytics Routes -------------------
@app.route("/campaign_analytics/<int:campaign_id>")
def campaign_analytics(campaign_id):
    if "role" not in session:
        return "Unauthorized", 403
    
    conn = get_db_connection()
    campaign = conn.execute('''
        SELECT c.*, u.name as charity_name 
        FROM campaigns c 
        JOIN users u ON c.charity_id = u.id 
        WHERE c.id = ?
    ''', (campaign_id,)).fetchone()
    
    # Calculate days active
    created_date = datetime.strptime(campaign['created_at'], "%Y-%m-%d %H:%M:%S")
    days_active = (datetime.utcnow() - created_date).days
    
    # Predict success probability
    success_probability = success_predictor.predict_success_probability({
        'goal_amount': campaign['goal_amount'],
        'description': campaign['description'],
        'is_emergency': campaign['is_emergency'],
        'charity_rating': 4.5,
        'days_active': days_active,
        'social_shares': 0
    })
    
    # Train success predictor
    all_campaigns = conn.execute('SELECT * FROM campaigns').fetchall()
    success_predictor.train_model(all_campaigns)
    
    conn.close()
    
    return render_template("campaign_analytics.html",
                         campaign=campaign,
                         success_probability=success_probability,
                         days_active=days_active)

@app.route("/admin/train_models", methods=["POST"])
def train_models():
    if "role" not in session or session["role"] != "admin":
        return "Unauthorized", 403
    
    try:
        conn = get_db_connection()
        
        # Train all models
        campaigns = conn.execute('SELECT * FROM campaigns').fetchall()
        donations = conn.execute('SELECT * FROM donations').fetchall()
        
        # Train recommender
        recommender.train_recommender(donations, campaigns)
        
        # Train fraud detector
        fraud_data = []
        for donation in donations:
            fraud_data.append({
                'amount': donation['amount'],
                'time_since_last_donation': 24,
                'donation_count': 1,
                'avg_donation_amount': donation['amount'],
                'is_emergency': 0
            })
        fraud_detector.train_model(fraud_data)
        
        # Train success predictor
        success_predictor.train_model(campaigns)
        
        conn.close()
        
        return jsonify({
            'message': 'AI models trained successfully',
            'recommender_trained': recommender.is_trained,
            'fraud_detector_trained': fraud_detector.is_trained,
            'success_predictor_trained': success_predictor.is_trained
        })
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500

# ------------------- Shared Pages -------------------
@app.route("/campaigns")
def all_campaigns():
    if "role" not in session:
        return redirect("/login")
    
    conn = get_db_connection()
    
    if session["role"] == "charity":
        # Check if charity is approved
        user = conn.execute(
            "SELECT status FROM users WHERE id = ?", 
            (session["user_id"],)
        ).fetchone()
        
        if user["status"] != "active":
            conn.close()
            return render_template("pending_approval.html")
        
        # Get charity's campaigns with like counts
        campaigns = conn.execute('''
            SELECT c.*, COUNT(cl.id) as like_count
            FROM campaigns c 
            LEFT JOIN campaign_likes cl ON c.id = cl.campaign_id
            WHERE c.charity_id = ? 
            GROUP BY c.id
            ORDER BY c.created_at DESC
        ''', (session["user_id"],)).fetchall()
    else:
        # Get all active campaigns for donors with like counts
        campaigns = conn.execute('''
            SELECT c.*, u.name as charity_name, 
                   COUNT(cl.id) as like_count,
                   EXISTS(SELECT 1 FROM campaign_likes cl2 WHERE cl2.campaign_id = c.id AND cl2.donor_id = ?) as user_liked
            FROM campaigns c 
            JOIN users u ON c.charity_id = u.id 
            LEFT JOIN campaign_likes cl ON c.id = cl.campaign_id
            WHERE c.status = 'active'
            GROUP BY c.id
            ORDER BY c.created_at DESC
        ''', (session["user_id"],)).fetchall()
    
    conn.close()
    return render_template("campaigns.html", campaigns=campaigns)

@app.route("/donations")
def all_donations():
    if "role" not in session:
        return redirect("/login")
    
    conn = get_db_connection()
    
    if session["role"] == "charity":
        # Get donations for charity's campaigns
        donations = conn.execute('''
            SELECT d.*, u.name as donor_name, c.title as campaign_title
            FROM donations d
            JOIN users u ON d.donor_id = u.id
            JOIN campaigns c ON d.campaign_id = c.id
            WHERE c.charity_id = ?
            ORDER BY d.donated_at DESC
        ''', (session["user_id"],)).fetchall()
        
        # Calculate statistics
        total_donated_result = conn.execute(
            "SELECT SUM(amount) FROM donations d JOIN campaigns c ON d.campaign_id = c.id WHERE c.charity_id = ?",
            (session["user_id"],)
        ).fetchone()
        total_donated = total_donated_result[0] if total_donated_result and total_donated_result[0] is not None else 0
        
        supporter_count_result = conn.execute(
            "SELECT COUNT(DISTINCT donor_id) FROM donations d JOIN campaigns c ON d.campaign_id = c.id WHERE c.charity_id = ?",
            (session["user_id"],)
        ).fetchone()
        supporter_count = supporter_count_result[0] if supporter_count_result else 0
        
        donation_count = len(donations)
        
    else:
        # Get donor's donations
        donations = conn.execute('''
            SELECT d.*, c.title as campaign_title, u.name as charity_name
            FROM donations d
            JOIN campaigns c ON d.campaign_id = c.id
            JOIN users u ON c.charity_id = u.id
            WHERE d.donor_id = ?
            ORDER BY d.donated_at DESC
        ''', (session["user_id"],)).fetchall()
        
        # Calculate statistics
        total_donated_result = conn.execute(
            "SELECT SUM(amount) FROM donations WHERE donor_id = ?",
            (session["user_id"],)
        ).fetchone()
        total_donated = total_donated_result[0] if total_donated_result and total_donated_result[0] is not None else 0
        
        donation_count = len(donations)
        supporter_count = 0  # Not applicable for donors
    
    conn.close()
    return render_template("donations.html", 
                         donations=donations,
                         total_donated=total_donated,
                         donation_count=donation_count,
                         supporter_count=supporter_count)

@app.route("/supporters")
def all_supporters():
    if "role" not in session or session["role"] != "charity":
        return redirect("/login")
    
    # Check if charity is approved
    conn = get_db_connection()
    user = conn.execute(
        "SELECT status FROM users WHERE id = ?", 
        (session["user_id"],)
    ).fetchone()
    
    if user["status"] != "active":
        conn.close()
        return render_template("pending_approval.html")
    
    # Get all donations for this charity with donor info
    all_donations = conn.execute('''
        SELECT 
            u.id as donor_id,
            u.name as donor_name,
            u.email as donor_email,
            d.id as donation_id,
            d.amount,
            d.donated_at,
            d.payment_id,
            c.title as campaign_title,
            c.category
        FROM donations d
        JOIN users u ON d.donor_id = u.id
        JOIN campaigns c ON d.campaign_id = c.id
        WHERE c.charity_id = ?
        ORDER BY u.name, d.donated_at DESC
    ''', (session["user_id"],)).fetchall()
    
    # Group donations by supporter
    supporters_dict = {}
    for donation in all_donations:
        donor_id = donation['donor_id']
        if donor_id not in supporters_dict:
            supporters_dict[donor_id] = {
                'donor_id': donor_id,
                'donor_name': donation['donor_name'],
                'donor_email': donation['donor_email'],
                'donation_count': 0,
                'total_donated': 0,
                'last_donation': None,
                'donations': []
            }
        
        # Add donation details
        donation_info = {
            'id': donation['donation_id'],
            'amount': donation['amount'],
            'date': donation['donated_at'],
            'payment_id': donation['payment_id'],
            'campaign_name': donation['campaign_title'],
            'category': donation['category']
        }
        
        supporters_dict[donor_id]['donations'].append(donation_info)
        supporters_dict[donor_id]['donation_count'] += 1
        supporters_dict[donor_id]['total_donated'] += donation['amount']
        
        # Update last donation date
        if (supporters_dict[donor_id]['last_donation'] is None or 
            donation['donated_at'] > supporters_dict[donor_id]['last_donation']):
            supporters_dict[donor_id]['last_donation'] = donation['donated_at']
    
    # Convert to list and sort by total donated (descending)
    supporters = list(supporters_dict.values())
    supporters.sort(key=lambda x: x['total_donated'], reverse=True)
    
    # Get total stats
    total_donations = sum(supporter['donation_count'] for supporter in supporters)
    total_amount = sum(supporter['total_donated'] for supporter in supporters)
    
    conn.close()
    
    return render_template("supporters.html", 
                         supporters=supporters,
                         total_donations=total_donations,
                         total_amount=total_amount)

# ------------------- Analytics Page -------------------
@app.route("/analytics")
def analytics():
    if "role" not in session or session["role"] != "charity":
        return redirect("/login")
    
    # Check if charity is approved
    conn = get_db_connection()
    user = conn.execute(
        "SELECT status FROM users WHERE id = ?", 
        (session["user_id"],)
    ).fetchone()
    
    if user["status"] != "active":
        conn.close()
        return render_template("pending_approval.html")
    
    # Get real analytics data from database
    charity_id = session["user_id"]
    
    # Total revenue
    total_revenue_result = conn.execute(
        "SELECT SUM(amount) FROM donations d JOIN campaigns c ON d.campaign_id = c.id WHERE c.charity_id = ?",
        (charity_id,)
    ).fetchone()
    total_revenue = total_revenue_result[0] if total_revenue_result and total_revenue_result[0] is not None else 0
    
    # Active campaigns count
    active_campaigns_result = conn.execute(
        "SELECT COUNT(*) FROM campaigns WHERE charity_id = ? AND status = 'active'",
        (charity_id,)
    ).fetchone()
    active_campaigns = active_campaigns_result[0] if active_campaigns_result else 0
    
    # Total supporters
    total_supporters_result = conn.execute(
        "SELECT COUNT(DISTINCT donor_id) FROM donations d JOIN campaigns c ON d.campaign_id = c.id WHERE c.charity_id = ?",
        (charity_id,)
    ).fetchone()
    total_supporters = total_supporters_result[0] if total_supporters_result else 0
    
    # Success rate (campaigns that reached their goal)
    successful_campaigns_result = conn.execute(
        "SELECT COUNT(*) FROM campaigns WHERE charity_id = ? AND raised_amount >= goal_amount AND goal_amount > 0",
        (charity_id,)
    ).fetchone()
    total_campaigns_result = conn.execute(
        "SELECT COUNT(*) FROM campaigns WHERE charity_id = ? AND goal_amount > 0",
        (charity_id,)
    ).fetchone()
    
    successful_campaigns = successful_campaigns_result[0] if successful_campaigns_result else 0
    total_campaigns = total_campaigns_result[0] if total_campaigns_result else 0
    success_rate = int((successful_campaigns / total_campaigns * 100)) if total_campaigns > 0 else 0
    
    # Monthly revenue data for charts (last 6 months)
    import datetime
    monthly_revenue = []
    monthly_labels = []
    
    for i in range(5, -1, -1):
        month_start = (datetime.datetime.now().replace(day=1) - datetime.timedelta(days=30*i)).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        month_end = (month_start + datetime.timedelta(days=32)).replace(day=1) - datetime.timedelta(days=1)
        
        month_revenue_result = conn.execute('''
            SELECT SUM(amount) 
            FROM donations d 
            JOIN campaigns c ON d.campaign_id = c.id 
            WHERE c.charity_id = ? AND d.donated_at BETWEEN ? AND ?
        ''', (charity_id, month_start.strftime("%Y-%m-%d %H:%M:%S"), month_end.strftime("%Y-%m-%d %H:%M:%S"))).fetchone()
        
        month_revenue = month_revenue_result[0] if month_revenue_result and month_revenue_result[0] is not None else 0
        monthly_revenue.append(float(month_revenue))
        monthly_labels.append(month_start.strftime("%b %Y"))
    
    # Campaign performance by category
    campaign_categories = conn.execute('''
        SELECT category, COUNT(*) as count, SUM(raised_amount) as total_raised
        FROM campaigns 
        WHERE charity_id = ?
        GROUP BY category
    ''', (charity_id,)).fetchall()
    
    category_labels = [cat['category'].title() for cat in campaign_categories]
    category_data = [float(cat['total_raised'] or 0) for cat in campaign_categories]
    
    # Top performing campaign
    top_campaign = conn.execute(
        "SELECT * FROM campaigns WHERE charity_id = ? ORDER BY raised_amount DESC LIMIT 1",
        (charity_id,)
    ).fetchone()
    
    # Campaign needing attention (lowest progress among active campaigns)
    low_campaign = conn.execute('''
        SELECT * FROM campaigns 
        WHERE charity_id = ? AND status = 'active' AND goal_amount > 0 
        ORDER BY (raised_amount / goal_amount) ASC 
        LIMIT 1
    ''', (charity_id,)).fetchone()
    
    # New supporters this month
    start_of_month = datetime.datetime.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    new_supporters_result = conn.execute('''
        SELECT COUNT(DISTINCT donor_id) 
        FROM donations d 
        JOIN campaigns c ON d.campaign_id = c.id 
        WHERE c.charity_id = ? AND d.donated_at >= ?
    ''', (charity_id, start_of_month.strftime("%Y-%m-%d %H:%M:%S"))).fetchone()
    new_supporters = new_supporters_result[0] if new_supporters_result else 0
    
    # Supporter growth calculation
    last_month_start = (start_of_month - datetime.timedelta(days=1)).replace(day=1)
    last_month_end = start_of_month - datetime.timedelta(days=1)
    
    last_month_supporters_result = conn.execute('''
        SELECT COUNT(DISTINCT donor_id) 
        FROM donations d 
        JOIN campaigns c ON d.campaign_id = c.id 
        WHERE c.charity_id = ? AND d.donated_at BETWEEN ? AND ?
    ''', (charity_id, last_month_start.strftime("%Y-%m-%d %H:%M:%S"), last_month_end.strftime("%Y-%m-%d %H:%M:%S"))).fetchone()
    
    last_month_supporters = last_month_supporters_result[0] if last_month_supporters_result else 0
    supporter_growth = int(((new_supporters - last_month_supporters) / last_month_supporters * 100)) if last_month_supporters > 0 else 0
    
    # Recent activities (last 7 donations + campaign creations)
    recent_donations = conn.execute('''
        SELECT d.*, u.name as donor_name, c.title as campaign_title
        FROM donations d
        JOIN users u ON d.donor_id = u.id
        JOIN campaigns c ON d.campaign_id = c.id
        WHERE c.charity_id = ?
        ORDER BY d.donated_at DESC
        LIMIT 7
    ''', (charity_id,)).fetchall()
    
    recent_campaigns = conn.execute('''
        SELECT * FROM campaigns 
        WHERE charity_id = ? 
        ORDER BY created_at DESC 
        LIMIT 2
    ''', (charity_id,)).fetchall()
    
    # Format recent activities
    recent_activities = []
    
    # Add donations to activities
    for donation in recent_donations:
        recent_activities.append({
            'type': 'donation',
            'icon': 'donate',
            'message': f"{donation['donor_name']} donated to {donation['campaign_title']}",
            'time': donation['donated_at'],
            'amount': donation['amount']
        })
    
    # Add campaign creations to activities
    for campaign in recent_campaigns:
        time_ago = get_time_ago(campaign['created_at'])
        recent_activities.append({
            'type': 'campaign',
            'icon': 'plus-circle',
            'message': f'New campaign "{campaign["title"]}" created',
            'time': time_ago
        })
    
    # Sort activities by time (most recent first)
    recent_activities.sort(key=lambda x: x['time'] if 'amount' not in x else x['time'], reverse=True)
    recent_activities = recent_activities[:7]  # Limit to 7 most recent activities
    
    conn.close()
    
    return render_template("analytics.html",
                         total_revenue=total_revenue,
                         active_campaigns=active_campaigns,
                         total_supporters=total_supporters,
                         success_rate=success_rate,
                         monthly_revenue=monthly_revenue,
                         monthly_labels=monthly_labels,
                         category_labels=category_labels,
                         category_data=category_data,
                         top_campaign=top_campaign or {'title': 'No campaigns', 'raised_amount': 0, 'goal_amount': 1},
                         low_campaign=low_campaign or {'title': 'No campaigns', 'raised_amount': 0, 'goal_amount': 1},
                         new_supporters=new_supporters,
                         supporter_growth=supporter_growth,
                         recent_activities=recent_activities)

def get_time_ago(timestamp):
    """Convert timestamp to human-readable time ago format"""
    import datetime
    
    if isinstance(timestamp, str):
        timestamp = datetime.datetime.strptime(timestamp, "%Y-%m-%d %H:%M:%S")
    
    now = datetime.datetime.now()
    diff = now - timestamp
    
    if diff.days > 0:
        return f"{diff.days} days ago"
    elif diff.seconds >= 3600:
        hours = diff.seconds // 3600
        return f"{hours} hours ago"
    elif diff.seconds >= 60:
        minutes = diff.seconds // 60
        return f"{minutes} minutes ago"
    else:
        return "Just now"

@app.route('/api/campaigns/<int:campaign_id>', methods=['PUT'])
def update_campaign(campaign_id):
    if 'user_id' not in session:
        return jsonify({'error': 'Unauthorized'}), 401
    
    data = request.get_json()
    
    # Update campaign in database
    try:
        if session['role'] == 'charity':
            conn = get_db_connection()
            
            # Verify the campaign belongs to the logged-in charity
            campaign = conn.execute(
                "SELECT * FROM campaigns WHERE id = ? AND charity_id = ?", 
                (campaign_id, session['user_id'])
            ).fetchone()
            
            if not campaign:
                conn.close()
                return jsonify({'error': 'Campaign not found or access denied'}), 404
            
            # Prepare update data
            update_data = {
                'title': data.get('title'),
                'description': data.get('description'),
                'category': data.get('category'),
                'goal_amount': float(data.get('goal_amount'))
            }
            
            # Update campaign in SQLite database
            conn.execute('''
                UPDATE campaigns 
                SET title = ?, description = ?, category = ?, goal_amount = ?
                WHERE id = ? AND charity_id = ?
            ''', (
                update_data['title'],
                update_data['description'], 
                update_data['category'],
                update_data['goal_amount'],
                campaign_id,
                session['user_id']
            ))
            
            conn.commit()
            conn.close()
            
            return jsonify({'message': 'Campaign updated successfully'})
        else:
            return jsonify({'error': 'Only charities can edit campaigns'}), 403
            
    except Exception as e:
        print(f"Error updating campaign: {str(e)}")
        return jsonify({'error': f'Database error: {str(e)}'}), 500

# ------------------- Gemini Chatbot Routes -------------------
@app.route("/api/chatbot/ask", methods=["POST"])
def chatbot_ask():
    """API endpoint for chatbot questions"""
    if "user_id" not in session:
        return jsonify({"error": "Please log in first"}), 401
    
    try:
        data = request.get_json()
        question = data.get("question", "").strip()
        
        if not question:
            return jsonify({"error": "Question is required"}), 400
        
        # Use Gemini chatbot
        if gemini_bot is None:
            return jsonify({
                "success": False,
                "response": "Chatbot service is currently unavailable. Please try again later.",
                "error": "Gemini not initialized"
            }), 500
        
        response = gemini_bot.get_response(question, session.get("role"))
        
        return jsonify({
            "success": True,
            "question": question,
            "response": response["answer"],
            "sources": response["sources"],
            "confidence": response["confidence"],
            "context_used": response.get("context_used", False),
            "timestamp": datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
        })
        
    except Exception as e:
        print(f"Chatbot error: {e}")
        return jsonify({
            "success": False,
            "response": "I'm having trouble processing your request right now. Please try again later.",
            "error": str(e)
        }), 500

@app.route("/api/chatbot/suggestions", methods=["GET"])
def chatbot_suggestions():
    """Get suggested questions for the chatbot"""
    suggestions = [
        "How many campaigns are there?",
        "What's the total donation amount?",
        "How many charities are registered?",
        "Show me pending charity approvals",
        "What are the active campaigns?",
        "How many emergency campaigns?",
        "What's the donation trend?",
        "How many users are registered?"
    ]
    
    return jsonify({"suggestions": suggestions})

@app.route("/api/chatbot/refresh", methods=["POST"])
def refresh_chatbot_context():
    """Refresh the chatbot's database context"""
    if "user_id" not in session:
        return jsonify({"error": "Please log in first"}), 401
    
    try:
        if gemini_bot:
            gemini_bot.refresh_context()
            return jsonify({
                "success": True,
                "message": "Chatbot context refreshed successfully!"
            })
        else:
            return jsonify({
                "success": False,
                "message": "Chatbot not initialized"
            }), 500
            
    except Exception as e:
        return jsonify({
            "success": False,
            "message": f"Error refreshing context: {str(e)}"
        }), 500
    
@app.route("/api/chatbot/test")
def chatbot_test():
    """Test if chatbot is working"""
    if gemini_bot:
        return jsonify({
            "status": "active",
            "has_context": len(gemini_bot.context_data) > 0,
            "context_length": len(gemini_bot.context_data)
        })
    else:
        return jsonify({"status": "inactive", "reason": "Gemini not initialized"})
    
@app.route("/api/chatbot/test_gemini")
def test_gemini():
    """Test if Gemini API is working"""
    try:
        if gemini_bot and gemini_bot.model:
            # Test with a simple question
            test_response = gemini_bot.model.generate_content("Say 'Hello World' in one word.")
            return jsonify({
                "status": "success",
                "gemini_response": test_response.text,
                "has_context": len(gemini_bot.context_data) > 0,
                "context_length": len(gemini_bot.context_data)
            })
        else:
            return jsonify({
                "status": "error", 
                "message": "Gemini bot not initialized",
                "gemini_bot_exists": gemini_bot is not None,
                "model_exists": gemini_bot.model is not None if gemini_bot else False
            })
    except Exception as e:
        return jsonify({
            "status": "error",
            "message": str(e)
        })

@app.route('/api/campaigns/<int:campaign_id>/predict', methods=['GET'])
def predict_campaign_completion(campaign_id):
    """Predict when a campaign will reach its goal using ML"""
    try:
        conn = get_db_connection()
        
        # Get campaign details
        campaign = conn.execute(
            "SELECT * FROM campaigns WHERE id = ?", (campaign_id,)
        ).fetchone()
        
        if not campaign:
            return jsonify({'error': 'Campaign not found'}), 404
        
        # Get donation history for this campaign
        donations = conn.execute('''
            SELECT amount, donated_at 
            FROM donations 
            WHERE campaign_id = ? 
            ORDER BY donated_at ASC
        ''', (campaign_id,)).fetchall()
        
        # Get similar campaigns for training data
        similar_campaigns = conn.execute('''
            SELECT c.*, 
                   (SELECT SUM(amount) FROM donations WHERE campaign_id = c.id) as total_raised,
                   (SELECT COUNT(*) FROM donations WHERE campaign_id = c.id) as donation_count,
                   (SELECT MAX(donated_at) FROM donations WHERE campaign_id = c.id) as last_donation
            FROM campaigns c 
            WHERE c.category = ? AND c.status = 'completed' AND c.goal_amount > 0
            LIMIT 100
        ''', (campaign['category'],)).fetchall()
        
        conn.close()
        
        # If no donations yet, use category-based prediction
        if not donations:
            prediction = predict_from_category(campaign, similar_campaigns)
        else:
            # Use time-series prediction based on actual donation data
            prediction = predict_from_donation_pattern(campaign, donations, similar_campaigns)
        
        return jsonify(prediction)
        
    except Exception as e:
        print(f"Prediction error: {str(e)}")
        return jsonify({'error': f'Prediction failed: {str(e)}'}), 500

def predict_from_category(campaign, similar_campaigns):
    """Predict completion based on similar campaigns in the same category"""
    if not similar_campaigns:
        # Fallback prediction if no similar campaigns
        return create_fallback_prediction(campaign)
    
    # Calculate average completion metrics from similar campaigns
    completion_rates = []
    completion_times = []
    
    for similar in similar_campaigns:
        if similar['total_raised'] and similar['goal_amount'] > 0:
            # Calculate completion rate (percentage per day)
            created_at = datetime.strptime(similar['created_at'], '%Y-%m-%d %H:%M:%S')
            if similar['last_donation']:
                last_donation = datetime.strptime(similar['last_donation'], '%Y-%m-%d %H:%M:%S')
                days_to_complete = (last_donation - created_at).days
                if days_to_complete > 0:
                    completion_rate = similar['total_raised'] / days_to_complete
                    completion_rates.append(completion_rate)
                    completion_times.append(days_to_complete)
    
    if completion_rates:
        avg_completion_rate = np.mean(completion_rates)
        avg_completion_time = np.mean(completion_times)
        
        # Adjust for current campaign's specifics
        remaining_amount = campaign['goal_amount'] - (campaign['raised_amount'] or 0)
        
        if avg_completion_rate > 0:
            predicted_days = remaining_amount / avg_completion_rate
        else:
            predicted_days = avg_completion_time
            
        # Add some randomness and bounds
        predicted_days = max(7, min(365, predicted_days))  # Between 1 week and 1 year
        
        confidence = min(0.7, len(completion_rates) / 20)  # Confidence based on sample size
        
    else:
        # Fallback to simple rule-based prediction
        return create_fallback_prediction(campaign)
    
    predicted_date = datetime.now() + timedelta(days=predicted_days)
    
    return {
        'campaign_id': campaign['id'],
        'predicted_completion_date': predicted_date.strftime('%B %d, %Y'),
        'days_remaining': int(predicted_days),
        'confidence': round(confidence, 2),
        'current_progress': round((campaign['raised_amount'] or 0) / campaign['goal_amount'] * 100, 1),
        'daily_rate_needed': remaining_amount / predicted_days,
        'notes': f'Based on {len(completion_rates)} similar {campaign["category"]} campaigns',
        'can_improve': True
    }

def predict_from_donation_pattern(campaign, donations, similar_campaigns):
    """Predict completion based on actual donation patterns"""
    # Convert donation data to time series
    donation_dates = []
    donation_amounts = []
    cumulative_amount = 0
    
    for donation in donations:
        donation_date = datetime.strptime(donation['donated_at'], '%Y-%m-%d %H:%M:%S')
        cumulative_amount += donation['amount']
        donation_dates.append(donation_date)
        donation_amounts.append(cumulative_amount)
    
    # Calculate days since start
    start_date = datetime.strptime(campaign['created_at'], '%Y-%m-%d %H:%M:%S')
    days_since_start = [(date - start_date).days for date in donation_dates]
    
    if len(days_since_start) < 2:
        # Not enough data points, use category-based prediction
        return predict_from_category(campaign, similar_campaigns)
    
    # Prepare data for linear regression
    X = np.array(days_since_start).reshape(-1, 1)
    y = np.array(donation_amounts)
    
    # Train linear regression model
    model = LinearRegression()
    model.fit(X, y)
    
    # Predict when goal will be reached
    goal_amount = campaign['goal_amount']
    current_progress = cumulative_amount
    
    if current_progress >= goal_amount:
        # Campaign already completed
        return {
            'campaign_id': campaign['id'],
            'predicted_completion_date': 'Already Completed',
            'days_remaining': 0,
            'confidence': 1.0,
            'current_progress': 100,
            'daily_rate_needed': 0,
            'notes': 'Campaign has already reached its goal!',
            'can_improve': False
        }
    
    # Predict days to completion
    try:
        days_to_goal = (goal_amount - model.intercept_) / model.coef_[0]
        predicted_days = max(0, days_to_goal - days_since_start[-1])
        
        # Calculate confidence based on R-squared and data points
        r_squared = model.score(X, y)
        confidence = min(0.9, max(0.3, r_squared * (len(donations) / 10)))
        
    except:
        # If regression fails, use simple projection
        avg_daily_rate = cumulative_amount / days_since_start[-1]
        predicted_days = (goal_amount - cumulative_amount) / avg_daily_rate if avg_daily_rate > 0 else 90
        confidence = 0.5
    
    # Apply bounds and calculate final prediction
    predicted_days = max(7, min(365, predicted_days))
    predicted_date = datetime.now() + timedelta(days=predicted_days)
    
    return {
        'campaign_id': campaign['id'],
        'predicted_completion_date': predicted_date.strftime('%B %d, %Y'),
        'days_remaining': int(predicted_days),
        'confidence': round(confidence, 2),
        'current_progress': round(current_progress / goal_amount * 100, 1),
        'daily_rate_needed': (goal_amount - current_progress) / predicted_days,
        'notes': f'Based on {len(donations)} donations with trend analysis',
        'can_improve': predicted_days > 30  # Suggest improvements if it will take more than 30 days
    }

def create_fallback_prediction(campaign):
    """Create a fallback prediction when there's insufficient data"""
    remaining_amount = campaign['goal_amount'] - (campaign['raised_amount'] or 0)
    
    # Simple rule-based prediction
    if campaign['is_emergency']:
        predicted_days = 30  # Emergency campaigns typically complete faster
        confidence = 0.6
    else:
        # Base prediction on goal amount
        if campaign['goal_amount'] <= 10000:
            predicted_days = 45
        elif campaign['goal_amount'] <= 50000:
            predicted_days = 90
        else:
            predicted_days = 180
        confidence = 0.5
    
    predicted_date = datetime.now() + timedelta(days=predicted_days)
    
    return {
        'campaign_id': campaign['id'],
        'predicted_completion_date': predicted_date.strftime('%B %d, %Y'),
        'days_remaining': predicted_days,
        'confidence': confidence,
        'current_progress': round((campaign['raised_amount'] or 0) / campaign['goal_amount'] * 100, 1),
        'daily_rate_needed': remaining_amount / predicted_days,
        'notes': 'Estimate based on campaign type and goal amount',
        'can_improve': True
    }

# ===== TESTING SUPPORT FOR LIKES =====

class TestCampaignLikes(unittest.TestCase):
    """Test cases for campaign likes functionality"""
    
    def setUp(self):
        """Set up test client and database"""
        self.app = app
        self.app.config['TESTING'] = True
        self.app.config['WTF_CSRF_ENABLED'] = False
        self.client = self.app.test_client()
        
        # Create temporary test database
        self.test_db = tempfile.NamedTemporaryFile(delete=False, suffix='.db')
        self.test_db_path = self.test_db.name
        self.test_db.close()
        
        # Initialize test database
        global DB_PATH
        self.original_db_path = DB_PATH
        DB_PATH = self.test_db_path
        init_db()
        
        # Create test data
        self.create_test_data()
    
    def tearDown(self):
        """Clean up test database"""
        global DB_PATH
        DB_PATH = self.original_db_path
        os.unlink(self.test_db_path)
    
    def create_test_data(self):
        """Create test users and campaigns"""
        conn = get_db_connection()
        
        # Create test donor
        donor_password = hashlib.sha256("donor123".encode()).hexdigest()
        conn.execute('''
            INSERT INTO users (name, email, password_hash, role, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', ("Test Donor", "donor@test.com", donor_password, "donor", "active", 
              datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")))
        
        # Create test charity
        charity_password = hashlib.sha256("charity123".encode()).hexdigest()
        conn.execute('''
            INSERT INTO users (name, email, password_hash, role, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', ("Test Charity", "charity@test.com", charity_password, "charity", "active",
              datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")))
        
        # Create test campaign
        conn.execute('''
            INSERT INTO campaigns (charity_id, title, description, category, goal_amount, 
                                 raised_amount, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ''', (2, "Test Campaign", "Test Description", "education", 10000, 0, "active",
              datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")))
        
        conn.commit()
        conn.close()
    
    def test_donor_can_like_campaign(self):
        """Test that a donor can like a campaign"""
        # Login as donor
        with self.client.session_transaction() as sess:
            sess['user_id'] = 1
            sess['name'] = 'Test Donor'
            sess['role'] = 'donor'
            sess['email'] = 'donor@test.com'
        
        # Like campaign
        response = self.client.post('/api/campaigns/1/like')
        self.assertEqual(response.status_code, 200)
        
        data = json.loads(response.data)
        self.assertTrue(data['success'])
        self.assertEqual(data['like_count'], 1)
        self.assertTrue(data['liked'])
    
    def test_donor_can_unlike_campaign(self):
        """Test that a donor can unlike a campaign"""
        # Login as donor
        with self.client.session_transaction() as sess:
            sess['user_id'] = 1
            sess['role'] = 'donor'
        
        # First like the campaign
        self.client.post('/api/campaigns/1/like')
        
        # Then unlike it
        response = self.client.post('/api/campaigns/1/unlike')
        self.assertEqual(response.status_code, 200)
        
        data = json.loads(response.data)
        self.assertTrue(data['success'])
        self.assertEqual(data['like_count'], 0)
        self.assertFalse(data['liked'])
    
    def test_cannot_like_same_campaign_twice(self):
        """Test that a donor cannot like the same campaign twice"""
        # Login as donor
        with self.client.session_transaction() as sess:
            sess['user_id'] = 1
            sess['role'] = 'donor'
        
        # Like campaign first time
        response1 = self.client.post('/api/campaigns/1/like')
        self.assertEqual(response1.status_code, 200)
        
        # Try to like again
        response2 = self.client.post('/api/campaigns/1/like')
        self.assertEqual(response2.status_code, 400)
        
        data = json.loads(response2.data)
        self.assertIn("already liked", data['error'])
    
    def test_get_likes_status(self):
        """Test getting likes status for a campaign"""
        # Login as donor
        with self.client.session_transaction() as sess:
            sess['user_id'] = 1
            sess['role'] = 'donor'
        
        # Like campaign
        self.client.post('/api/campaigns/1/like')
        
        # Get status
        response = self.client.get('/api/campaigns/1/likes_status')
        self.assertEqual(response.status_code, 200)
        
        data = json.loads(response.data)
        self.assertEqual(data['like_count'], 1)
        self.assertTrue(data['user_liked'])
    
    def test_likes_not_visible_to_non_donors(self):
        """Test that non-donors cannot like campaigns"""
        # Try to like without login
        response = self.client.post('/api/campaigns/1/like')
        self.assertEqual(response.status_code, 403)
    
    def test_multiple_donors_can_like_same_campaign(self):
        """Test that multiple donors can like the same campaign"""
        # Create another test donor in database
        conn = get_db_connection()
        donor_password = hashlib.sha256("donor456".encode()).hexdigest()
        conn.execute('''
            INSERT INTO users (name, email, password_hash, role, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', ("Another Donor", "donor2@test.com", donor_password, "donor", "active",
              datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")))
        conn.commit()
        conn.close()
        
        # First donor likes
        with self.client.session_transaction() as sess:
            sess['user_id'] = 1
            sess['role'] = 'donor'
        self.client.post('/api/campaigns/1/like')
        
        # Second donor likes
        with self.client.session_transaction() as sess:
            sess['user_id'] = 3
            sess['role'] = 'donor'
        response = self.client.post('/api/campaigns/1/like')
        self.assertEqual(response.status_code, 200)
        
        data = json.loads(response.data)
        self.assertEqual(data['like_count'], 2)
    
    def test_charity_can_see_likes_on_dashboard(self):
        """Test that charity can see likes count on their campaigns"""
        # Add likes to campaign
        conn = get_db_connection()
        liked_at = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
        conn.execute('''
            INSERT INTO campaign_likes (campaign_id, donor_id, liked_at)
            VALUES (?, ?, ?)
        ''', (1, 1, liked_at))
        conn.commit()
        conn.close()
        
        # Query campaign with like count
        conn = get_db_connection()
        campaign = conn.execute('''
            SELECT c.*, COUNT(cl.id) as like_count
            FROM campaigns c
            LEFT JOIN campaign_likes cl ON c.id = cl.campaign_id
            WHERE c.id = 1
            GROUP BY c.id
        ''').fetchone()
        conn.close()
        
        self.assertEqual(campaign['like_count'], 1)
    
    def test_most_liked_campaigns_leaderboard(self):
        """Test getting most liked campaigns"""
        conn = get_db_connection()
        
        # Add multiple likes
        for i in range(1, 4):
            liked_at = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
            conn.execute('''
                INSERT INTO campaign_likes (campaign_id, donor_id, liked_at)
                VALUES (?, ?, ?)
            ''', (1, i, liked_at))
        
        conn.commit()
        conn.close()
        
        # Get leaderboard
        response = self.client.get('/api/campaigns/likes/leaderboard?limit=5')
        self.assertEqual(response.status_code, 200)
        
        data = json.loads(response.data)
        self.assertGreater(len(data['most_liked_campaigns']), 0)
        self.assertEqual(data['most_liked_campaigns'][0]['like_count'], 3)

def run_likes_tests():
    """Run all likes tests"""
    print("\n" + "="*60)
    print("RUNNING CAMPAIGN LIKES TESTS")
    print("="*60)
    
    # Create test suite
    suite = unittest.TestLoader().loadTestsFromTestCase(TestCampaignLikes)
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    
    # Print summary
    print("\n" + "="*60)
    if result.wasSuccessful():
        print("✅ ALL LIKES TESTS PASSED!")
    else:
        print("❌ SOME LIKES TESTS FAILED!")
        print(f"Failures: {len(result.failures)}")
        print(f"Errors: {len(result.errors)}")
    print("="*60 + "\n")
    
    return result.wasSuccessful()

# ===== TESTING SUPPORT =====

def init_test_database(db_path):
    """Initialize test database - used by test cases"""
    global DB_PATH
    original_db_path = DB_PATH
    DB_PATH = db_path
    init_db()
    DB_PATH = original_db_path

def get_test_client():
    """Get test client for testing"""
    app.config['TESTING'] = True
    app.config['WTF_CSRF_ENABLED'] = False
    return app.test_client()

# ===== ERROR HANDLERS FOR TESTING =====

@app.errorhandler(404)
def not_found_error(error):
    return "Page not found", 404

@app.errorhandler(500)
def internal_error(error):
    return "Internal server error", 500

@app.errorhandler(403)
def forbidden_error(error):
    return "Access forbidden", 403

# ------------------- Run App -------------------
if __name__ == "__main__":
    # Check if running tests
    if len(sys.argv) > 1 and sys.argv[1] == "test":
        # Run likes tests
        success = run_likes_tests()
        sys.exit(0 if success else 1)
    else:
        app.run(debug=True)