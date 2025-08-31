import os
import json
import sqlite3
from datetime import datetime, date
from flask import Flask, request, jsonify
import requests
import re
from typing import Dict, List, Optional

app = Flask(__name__)

# Configuration
WHATSAPP_TOKEN = os.getenv('WHATSAPP_TOKEN')
WHATSAPP_PHONE_NUMBER_ID = os.getenv('WHATSAPP_PHONE_NUMBER_ID')
VERIFY_TOKEN = os.getenv('VERIFY_TOKEN')

# Database setup
def init_db():
    conn = sqlite3.connect('protein_tracker.db')
    cursor = conn.cursor()
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            phone_number TEXT PRIMARY KEY,
            name TEXT,
            daily_protein_goal INTEGER DEFAULT 50,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS protein_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            phone_number TEXT,
            food_item TEXT,
            protein_amount REAL,
            log_date DATE,
            log_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (phone_number) REFERENCES users (phone_number)
        )
    ''')
    
    conn.commit()
    conn.close()

# Food database with protein content (grams per 100g)
FOOD_PROTEIN_DB = {
    'chicken breast': 31.0,
    'eggs': 13.0,
    'egg': 13.0,
    'salmon': 25.0,
    'tuna': 30.0,
    'beef': 26.0,
    'pork': 27.0,
    'lentils': 9.0,
    'chickpeas': 8.0,
    'almonds': 21.0,
    'peanuts': 26.0,
    'milk': 3.4,
    'yogurt': 10.0,
    'cheese': 25.0,
    'tofu': 8.0,
    'quinoa': 4.4,
    'oats': 17.0,
    'protein powder': 80.0,
    'whey protein': 80.0,
    'greek yogurt': 17.0,
    'cottage cheese': 11.0,
    'turkey': 29.0,
    'fish': 22.0,
    'beans': 9.0,
    'nuts': 20.0,
    'seeds': 18.0
}

class ProteinTracker:
    def __init__(self):
        init_db()
    
    def register_user(self, phone_number: str, name: str = None):
        conn = sqlite3.connect('protein_tracker.db')
        cursor = conn.cursor()
        
        cursor.execute('''
            INSERT OR IGNORE INTO users (phone_number, name) 
            VALUES (?, ?)
        ''', (phone_number, name))
        
        conn.commit()
        conn.close()
    
    def set_protein_goal(self, phone_number: str, goal: int):
        conn = sqlite3.connect('protein_tracker.db')
        cursor = conn.cursor()
        
        cursor.execute('''
            UPDATE users SET daily_protein_goal = ? WHERE phone_number = ?
        ''', (goal, phone_number))
        
        conn.commit()
        conn.close()
    
    def log_protein(self, phone_number: str, food_item: str, protein_amount: float):
        conn = sqlite3.connect('protein_tracker.db')
        cursor = conn.cursor()
        
        cursor.execute('''
            INSERT INTO protein_logs (phone_number, food_item, protein_amount, log_date)
            VALUES (?, ?, ?, ?)
        ''', (phone_number, food_item, protein_amount, date.today()))
        
        conn.commit()
        conn.close()
    
    def get_daily_total(self, phone_number: str) -> float:
        conn = sqlite3.connect('protein_tracker.db')
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT SUM(protein_amount) FROM protein_logs 
            WHERE phone_number = ? AND log_date = ?
        ''', (phone_number, date.today()))
        
        result = cursor.fetchone()
        conn.close()
        
        return result[0] if result[0] else 0.0
    
    def get_user_goal(self, phone_number: str) -> int:
        conn = sqlite3.connect('protein_tracker.db')
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT daily_protein_goal FROM users WHERE phone_number = ?
        ''', (phone_number,))
        
        result = cursor.fetchone()
        conn.close()
        
        return result[0] if result else 50

tracker = ProteinTracker()

def parse_food_input(text: str) -> Optional[Dict]:
    """Parse user input to extract food item and quantity"""
    text = text.lower().strip()
    
    # Remove common prefixes
    prefixes = ['i ate', 'i had', 'ate', 'had', 'consumed', 'i consumed']
    for prefix in prefixes:
        if text.startswith(prefix):
            text = text[len(prefix):].strip()
    
    # Look for quantity patterns
    quantity_patterns = [
        r'(\d+(?:\.\d+)?)\s*g(?:rams?)?\s+(?:of\s+)?(.+)',
        r'(\d+(?:\.\d+)?)\s*(?:grams?\s+)?(?:of\s+)?(.+)',
        r'(.+?)\s+(\d+(?:\.\d+)?)\s*g(?:rams?)?',
        r'(\d+(?:\.\d+)?)\s*(.+)',
    ]
    
    for pattern in quantity_patterns:
        match = re.search(pattern, text)
        if match:
            if pattern.startswith('(.+?)'):  # food first, then quantity
                food_item = match.group(1).strip()
                quantity = float(match.group(2))
            else:  # quantity first, then food
                quantity = float(match.group(1))
                food_item = match.group(2).strip()
            
            # Find matching food in database
            protein_per_100g = None
            for food_key, protein_val in FOOD_PROTEIN_DB.items():
                if food_key in food_item or food_item in food_key:
                    protein_per_100g = protein_val
                    break
            
            if protein_per_100g:
                protein_amount = (quantity / 100) * protein_per_100g
                return {
                    'food_item': food_item,
                    'quantity': quantity,
                    'protein_amount': round(protein_amount, 1)
                }
    
    # If no quantity found, assume 100g
    for food_key, protein_val in FOOD_PROTEIN_DB.items():
        if food_key in text or text in food_key:
            return {
                'food_item': text,
                'quantity': 100,
                'protein_amount': protein_val
            }
    
    return None

def send_whatsapp_message(phone_number: str, message: str):
    """Send message via WhatsApp Business API"""
    url = f"https://graph.facebook.com/v18.0/{WHATSAPP_PHONE_NUMBER_ID}/messages"
    
    headers = {
        'Authorization': f'Bearer {WHATSAPP_TOKEN}',
        'Content-Type': 'application/json'
    }
    
    data = {
        'messaging_product': 'whatsapp',
        'to': phone_number,
        'type': 'text',
        'text': {'body': message}
    }
    
    response = requests.post(url, headers=headers, json=data)
    return response.json()

def process_message(phone_number: str, message: str) -> str:
    """Process incoming message and return response"""
    message = message.lower().strip()
    
    # Register user if first time
    tracker.register_user(phone_number)
    
    # Handle commands
    if message.startswith('/start') or message in ['hi', 'hello', 'start']:
        return """🍗 Welcome to Protein Tracker Bot! 

I'll help you track your daily protein intake. Here's what I can do:

📝 Log protein: Just tell me what you ate
   Example: "100g chicken breast" or "2 eggs"

🎯 Set goal: "/goal 80" to set 80g daily target

📊 Check progress: "/status" to see today's total

🍎 Supported foods: chicken, eggs, salmon, beans, nuts, protein powder, and many more!

What did you eat today?"""
    
    elif message.startswith('/goal'):
        try:
            goal = int(message.split()[1])
            tracker.set_protein_goal(phone_number, goal)
            return f"✅ Daily protein goal set to {goal}g!"
        except (IndexError, ValueError):
            return "❌ Please specify a valid goal. Example: /goal 80"
    
    elif message.startswith('/status'):
        daily_total = tracker.get_daily_total(phone_number)
        goal = tracker.get_user_goal(phone_number)
        percentage = (daily_total / goal) * 100
        
        status_emoji = "🎯" if percentage >= 100 else "📈" if percentage >= 75 else "⚠️"
        
        return f"""{status_emoji} Today's Protein Status:

💪 Current: {daily_total}g
🎯 Goal: {goal}g
📊 Progress: {percentage:.1f}%

{get_progress_bar(percentage)}

{get_motivational_message(percentage)}"""
    
    elif message.startswith('/help'):
        return """🤖 Protein Tracker Commands:

📝 Log food: "100g chicken" or "2 eggs"
🎯 Set goal: "/goal 80"
📊 Check status: "/status"
❓ Help: "/help"

Just type what you ate and I'll calculate the protein!"""
    
    else:
        # Try to parse as food input
        food_data = parse_food_input(message)
        
        if food_data:
            tracker.log_protein(phone_number, food_data['food_item'], food_data['protein_amount'])
            
            daily_total = tracker.get_daily_total(phone_number)
            goal = tracker.get_user_goal(phone_number)
            
            return f"""✅ Logged: {food_data['food_item']} ({food_data['quantity']}g)
💪 Protein added: {food_data['protein_amount']}g

📊 Today's total: {daily_total}g / {goal}g
{get_progress_bar((daily_total / goal) * 100)}

Keep it up! 💪"""
        
        else:
            return """❌ I couldn't recognize that food item. 

Try formats like:
• "100g chicken breast"
• "2 eggs"
• "1 cup milk"

Or type /help for more options."""

def get_progress_bar(percentage: float) -> str:
    """Generate a visual progress bar"""
    filled = int(percentage / 10)
    empty = 10 - filled
    return f"{'🟢' * filled}{'⚪' * empty} {percentage:.1f}%"

def get_motivational_message(percentage: float) -> str:
    """Get motivational message based on progress"""
    if percentage >= 100:
        return "🎉 Goal achieved! Excellent work!"
    elif percentage >= 75:
        return "🔥 You're almost there! Keep pushing!"
    elif percentage >= 50:
        return "💪 Good progress! You're halfway there!"
    elif percentage >= 25:
        return "🌟 Great start! Keep adding protein!"
    else:
        return "🚀 Let's get started! Every gram counts!"

@app.route('/webhook', methods=['GET', 'POST'])
def webhook():
    if request.method == 'GET':
        # Webhook verification
        verify_token = request.args.get('hub.verify_token')
        if verify_token == VERIFY_TOKEN:
            return request.args.get('hub.challenge')
        return 'Forbidden', 403
    
    elif request.method == 'POST':
        # Handle incoming messages
        data = request.get_json()
        
        if data.get('object') == 'whatsapp_business_account':
            for entry in data.get('entry', []):
                for change in entry.get('changes', []):
                    if change.get('field') == 'messages':
                        messages = change.get('value', {}).get('messages', [])
                        
                        for message in messages:
                            phone_number = message.get('from')
                            message_type = message.get('type')
                            
                            if message_type == 'text':
                                text = message.get('text', {}).get('body', '')
                                
                                # Process message and send response
                                response = process_message(phone_number, text)
                                send_whatsapp_message(phone_number, response)
        
        return jsonify({'status': 'ok'})

if __name__ == '__main__':
    # Set environment variables before running:
    # export WHATSAPP_TOKEN="your_token_here"
    # export WHATSAPP_PHONE_NUMBER_ID="your_phone_number_id"
    # export VERIFY_TOKEN="your_verify_token"
    
    app.run(debug=True, port=5000)