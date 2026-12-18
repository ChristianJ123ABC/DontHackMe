#2FA, recovery codes and validation helpers (moved from server.py)
import re, os, string, secrets
from dotenv import load_dotenv
from cryptography.fernet import Fernet
from werkzeug.security import generate_password_hash, check_password_hash
from extensions import mysql
from functools import wraps
from flask import session, flash, redirect, url_for

#The Fernet key is read as soon as this file is imported, so .env has to be loaded first
load_dotenv(override=True)
f = Fernet(os.getenv("TOTP_ENCRYPTION_KEY").encode()) #Uses a base64 encoded, 32 byte key from environment variables


# #
#  2FA RECOVERY CODES
# #
codeCombination = string.ascii_uppercase+string.digits

#Generates 8 recovery codes in the format XXXX-XXXX, which are then hashed and stored in the respective user's recovery codes table
def generateRecoveryCodes(userId):
    cursor = mysql.connection.cursor()
    cursor.execute("DELETE FROM recovery_codes WHERE user_id = %s", (userId,)) #Reset existing codes for new ones
    codes = []
    for _ in range(8):
        codeFormat = "".join(secrets.choice(codeCombination) for _ in range (8))
        code = codeFormat[:4] + "-" + codeFormat[4:] #adds in a hyphen in the middle of the codes 
        codes.append(code)
        cursor.execute("INSERT INTO recovery_codes (user_id, code_hash) VALUES (%s, %s)", (userId, generate_password_hash(code))) #Hash codes with scrypt with a salt of 16
    cursor.close()
    return codes


#Single use recovery code
def useRecoveryCode(userId, code):
    #Accepts formats: XXXX-XXXX, xxxx-xxxx, XXXX XXXX and xxxx xxxx
    normalisation = code.replace("-", "").replace(" ", "").upper()

    if len(normalisation) != 8:
        return False
    
    correctCode = normalisation[:4] + "-" + normalisation[4:]

    cursor = mysql.connection.cursor()
    cursor.execute("SELECT id, code_hash FROM recovery_codes WHERE user_id = %s", (userId,))
    rows = cursor.fetchall()

    for row in rows:
        if check_password_hash(row["code_hash"], correctCode):
            cursor.execute("DELETE FROM recovery_codes WHERE id = %s", (row["id"],))
            mysql.connection.commit()
            cursor.close()
            return correctCode, len(rows)-1
        
    cursor.close()
    return False


# #
# VALIDATION + ENCRYPTION FUNCTIONS
# # 
#2FA Encryption (encrypted via AES-128)
def encrypt2fa(plaintext):
    return f.encrypt(plaintext.encode()).decode()

def decrypt2fa(ciphertext):
    return f.decrypt(ciphertext.encode()).decode()

#Format: mail@domain.com / john.email@domain.com
def validEmail(email):
    return re.match(r'^[a-zA-Z0-9_+&*-]+(?:\.[a-zA-Z0-9_+&*-]+)*@(?:[a-zA-Z0-9-]+\.)+[a-zA-Z]{2,7}$', email)

def emailExists(email):
    cursor = mysql.connection.cursor()
    cursor.execute("SELECT email FROM users WHERE email = %s", (email,))
    user = cursor.fetchone()
    cursor.close()
    return user

def usernameExists(username):
    cursor = mysql.connection.cursor()
    cursor.execute("SELECT username FROM users WHERE username = %s", (username,))
    user = cursor.fetchone()
    cursor.close()
    return user

#FOLLOWS NIST SP800-63B-4 (Minimum 15 characters, maximum 128 characters, no commonly breached passwords, no forced complexity)
def isPasswordValid(password):
    if len(password) < 15 or len(password) > 128:
            return False

    
    with open("data/passwords.txt", encoding="utf-8", errors="ignore") as textFile:
        for line in textFile:
            if line.strip().lower() == password.lower():
                return "breached"

    return True




#Sends logged-out users to the login page (Replaces the same check at the start of most routes)
def login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            flash("You need to be logged in.", "danger")
            return redirect(url_for("auth.login")) 
        return view(*args, **kwargs)
    return wrapper