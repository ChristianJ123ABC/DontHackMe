
#Register, login, 2FA, recovery codes, forgot/reset password and logout (moved from server.py)
import pyotp, qrcode, base64
from io import BytesIO
from datetime import datetime, timedelta
from flask import Blueprint, render_template, redirect, url_for, request, session, flash
from werkzeug.security import generate_password_hash, check_password_hash
from extensions import mysql, rateLimiter
from security import (validEmail, emailExists, usernameExists, isPasswordValid,
                      encrypt2fa, decrypt2fa, generateRecoveryCodes, useRecoveryCode)

authBlueprint = Blueprint("auth", __name__)

# - - - - - - - - - - 
#  USER AUTHENTICATION (ORDER: Register, 2FA Verification, Login, 2FA Login, 2FA Recovery Codes)
# - - - - - - - - - -

@authBlueprint.route("/register", methods=["GET", "POST"])
@rateLimiter.limit("5 per minute; 20 per hour", methods=["POST"])
def register():

    if "user_id" in session:
        return redirect(url_for("learning.dashboard"))

    elif request.method == "GET":
        return render_template("register.html")

    username = request.form["username"].strip()
    password = request.form["password"]
    email = request.form["email"].strip().lower()
    

    if isPasswordValid(password) == "breached":
        flash("Password is commonly breached, try again", "danger")
        return render_template("register.html", email=email, username=username)

    if usernameExists(username) or not validEmail(email) or emailExists(email) or isPasswordValid(password) == False or len(username) > 50 or len(username) < 3:
        flash("Error, try again", "danger")
        return render_template("register.html", email=email, username=username)



    else:
        secret = pyotp.random_base32()
        encryptSecret = encrypt2fa(secret) 
        cursor = mysql.connection.cursor()
        cursor.execute("INSERT INTO users (username, email, hashed_password, twofa_confirmed, twofa_secret) VALUES (%s, %s, %s, 0, %s)", (username, email, generate_password_hash(password),encryptSecret))
        mysql.connection.commit()
        pendingId = cursor.lastrowid 
        cursor.close()

        #Creating Temporary details used to identify the user and confirm 2FA TOTP code, but not allow them into the dashboard.
        session.clear()
        session["pending_user_id"] = pendingId
        session["expiry"] = (datetime.now()+timedelta(minutes=15)).timestamp() #Gives the user 15 minutes to activate 2FA before expiring the session.

        return redirect(url_for("auth.register_2fa")) #/register/2fa


@authBlueprint.route("/register/2fa", methods = ["GET", "POST"])
@rateLimiter.limit("5 per minute; 20 per hour", methods=["POST"])
def register_2fa():
    if datetime.now().timestamp() > session.get("expiry",0):
        session.clear()
        flash("Expiration time run out, you can login in with your details but you still have to activate 2FA", "warning")
        return redirect(url_for("auth.login"))

    

    cursor = mysql.connection.cursor()
    cursor.execute("SELECT id, email, twofa_confirmed, twofa_secret FROM users WHERE id = %s", (session["pending_user_id"],))
    user = cursor.fetchone()

    if not user:
        cursor.close()
        session.clear()
        return redirect(url_for("auth.login"))

    #If user trys to access this page with 2FA already enabled
    if user["twofa_confirmed"] == 1:
        cursor.close()
        return redirect(url_for("auth.login_2fa")) #/login/2fa

    secret = decrypt2fa(user["twofa_secret"])

    if request.method == "POST":
        if pyotp.TOTP(secret).verify(request.form["code"]):
            cursor.execute("UPDATE users set twofa_confirmed = 1 WHERE id = %s", (user["id"],))
            codes = generateRecoveryCodes(user["id"])
            mysql.connection.commit()
            cursor.close()
            session.clear()
            flash("Account created. Make sure to save these recovery codes incase you lose your 2FA device. These codes are single use.", "success")
            return render_template("recovery_codes.html", codes=codes) 
        flash("Invalid code. Try again", "danger")

    cursor.close()

    uri = pyotp.totp.TOTP(secret).provisioning_uri(name=user["email"], issuer_name="DontHackMe")
    img = qrcode.make(uri)
    buf = BytesIO()
    img.save(buf, format="PNG")
    qr_b64 = base64.b64encode(buf.getvalue()).decode()

    return render_template("register_2fa.html", qr_code=qr_b64, secret=secret) 


@authBlueprint.route("/login", methods=["GET", "POST"])
@rateLimiter.limit("5 per minute; 30 per hour", methods=["POST"])
def login():
    if "user_id" in session:
        return redirect(url_for("learning.dashboard"))
    
    if request.method == "GET":
        return render_template("login.html")

    

    email = request.form["email"].strip()
    password = request.form["password"]

    cursor = mysql.connection.cursor()
    cursor.execute("SELECT email,hashed_password,id,twofa_confirmed,twofa_secret from users WHERE email = %s", (email,))
    user = cursor.fetchone()
    cursor.close()

    if not user or not check_password_hash(user["hashed_password"], password):
        flash("Invalid email or password, please try again", "danger")
        return render_template("login.html")

    #Redirect to 2FA when details are correct, then assign temporary details to assign identity to the user, but not allow access to the page.
    session.clear()
    session["pending_user_id"] = user["id"]

    #If register was abandoned at the QR code, redo the process to make them verify 2FA again.
    if user["twofa_confirmed"] == 0:
        session.clear()
        session["pending_user_id"] = user["id"]
        session["expiry"] = (datetime.now()+timedelta(minutes=15)).timestamp() #Gives the user 15 minutes to activate 2FA before expiring the session.
        return redirect(url_for("auth.register_2fa")) #/register/2fa

    return render_template("login_2fa.html")

@authBlueprint.route("/login/2fa", methods=["GET", "POST"])
@rateLimiter.limit("5 per minute; 20 per hour", methods=["POST"])
def login_2fa():

    if "pending_user_id" not in session:
        return redirect(url_for("auth.login"))

    if request.method == "POST":
        cursor = mysql.connection.cursor()
        cursor.execute("SELECT username,email,hashed_password,id,twofa_confirmed,twofa_secret FROM users where id = %s", (session["pending_user_id"],))
        user = cursor.fetchone()
        cursor.close()

        if not user:
            flash("Your login session has expired, please log in again.", "danger")
            return redirect(url_for("auth.login"))
        
        secret = decrypt2fa(user["twofa_secret"])

        #Compares form input to TOTP authenticator code
        if user and user["twofa_confirmed"] == 1 and pyotp.TOTP(secret).verify(request.form["code"]):
            session.clear()
            session["user_id"] = user["id"]
            session["email"] = user["email"]
            session["username"] = user["username"]
            session.permanent = True

            cursor = mysql.connection.cursor()
            cursor.execute("SELECT password_reset_at FROM users WHERE id = %s", (user["id"],))
            row = cursor.fetchone()
            cursor.close()

            if row and row["password_reset_at"]:
                flash("Your password was last reset on " + row["password_reset_at"].strftime("%Y-%m-%d %H:%M:%S") + ". If this was not you, please reset your password immediately.", "warning")

            return redirect(url_for("learning.dashboard"))

        flash("Invalid code", "danger")

    return render_template("login_2fa.html")





#Alternative way to sign into account IF you lose your authenticator
@authBlueprint.route("/recovery", methods = ["GET", "POST"])
@rateLimiter.limit("5 per minute; 30 per hour", methods=["POST"])
def recovery():
    userId = session.get("pending_user_id")

    if userId is None:
        return redirect(url_for("auth.login"))

    if request.method == "GET":
        return render_template("recovery.html")

    result =  useRecoveryCode(userId, request.form["code"])
    
    if result:
        code, remaining = result #Assigns correctCode and remaining rows left
        session.clear()
        session["user_id"] = userId
        session.permanent = True
        cursor = mysql.connection.cursor()
        cursor.execute("SELECT password_reset_at FROM users WHERE id = %s", (session["user_id"],))
        row = cursor.fetchone()
        cursor.close()
        if row and row["password_reset_at"]:
            flash("Your password was last reset on " + row["password_reset_at"].strftime("%Y-%m-%d %H:%M:%S") + ". If this was not you, please reset your password immediately.", "warning")

        flash(f"Recovery code {code} has been used. {remaining} codes remaining.", "success")
        return redirect(url_for("learning.dashboard"))

    
    flash("Invalid recovery code", "danger")
    return render_template("recovery.html")


@authBlueprint.route("/forgot-password", methods = ["GET", "POST"])
@rateLimiter.limit("5 per minute; 10 per hour", methods=["POST"])
def forgot_password():
    if request.method == "POST":
        details = request.form["details"].strip().lower()
        totpCode = request.form["totpCode"].strip()
        recoveryCode = request.form["recoveryCode"].strip()
        normalisation = recoveryCode.replace("-", "").replace(" ", "").upper() #Accepts code formats: XXXX-XXXX, xxxx-xxxx, XXXX XXXX and xxxx xxxx

        if len(details) > 255 or len(totpCode) > 6 or len(normalisation) > 8:
            flash("Invalid input", "danger")
            return render_template("forgot_password.html")

        correctCode = normalisation[:4] + "-" + normalisation[4:]
        cursor = mysql.connection.cursor()

        #Used to differentiate if the user chose their email or username to identify themselves
        if "@" in details:
            cursor.execute("SELECT id, twofa_secret FROM users WHERE email = %s", (details,))
        else:
            cursor.execute("SELECT id, twofa_secret FROM users WHERE username = %s", (details,))
        user = cursor.fetchone()
        cursor.close()

    
        if user:
            totpVerify = pyotp.TOTP(decrypt2fa(user["twofa_secret"])).verify(totpCode, valid_window=1) #Allows for a 30 second window before and after the current time to account for clock drift
            cursor = mysql.connection.cursor()
            cursor.execute("SELECT id,code_hash FROM recovery_codes WHERE user_id = %s", (user["id"],))
            rows = cursor.fetchall()
            cursor.close()

            recoveryVerify = any(check_password_hash(row["code_hash"], correctCode) for row in rows)

            #Allows user to reset password if TOTP and recovery code are valid
            #Provide temporary details to identify the user and allow them to reset their password, but not allow access to the dashboard.
            if totpVerify and recoveryVerify:
                session.clear()
                session["reset_user_id"] = user["id"]
                session["resetExpiry"] = (datetime.now()+timedelta(minutes=5)).timestamp() 
                return redirect(url_for("auth.reset_password"))
            
        flash("TOTP or recovery code is invalid", "danger")

    return render_template("forgot_password.html")

@authBlueprint.route("/reset-password", methods = ["GET", "POST"])
@rateLimiter.limit("10 per hour", methods=["POST"])
def reset_password():
    #Send user back to forgot password if session expired or they try to access the page without going through the forgot password process
    if "reset_user_id" not in session or datetime.now().timestamp() > session.get("resetExpiry",0):
        session.clear()
        return redirect(url_for("auth.forgot_password"))

    if request.method == "POST":
        password = request.form["password"]
        confirmPassword = request.form["confirmPassword"]
        cursor = mysql.connection.cursor()
        cursor.execute("SELECT hashed_password from users WHERE id = %s", (session["reset_user_id"],))
        user = cursor.fetchone()
        cursor.close()
        if password != confirmPassword:
            flash("Passwords do not match", "danger")
            return render_template("reset_password.html")

        if isPasswordValid(password) == "breached":
            flash("Password is commonly breached, try again", "danger")
            return render_template("reset_password.html")
        
        if isPasswordValid(password) == False:
            flash("Error, try again", "danger")
            return render_template("reset_password.html")

        if check_password_hash(user["hashed_password"], password):
            flash("New password cannot be the same as the old password", "danger")
            return render_template("reset_password.html")
            

        else:
            cursor = mysql.connection.cursor()
            cursor.execute("UPDATE users SET hashed_password = %s, password_reset_at = NOW() WHERE id = %s", (generate_password_hash(password), session["reset_user_id"]))
            mysql.connection.commit()
            cursor.close()
            session.clear()
            flash("Password reset successfully", "success")
            return redirect(url_for("auth.login"))

    return render_template("reset_password.html")
 

@authBlueprint.route('/logout')
def logout():
    session.clear()
    return redirect(url_for("auth.login"))