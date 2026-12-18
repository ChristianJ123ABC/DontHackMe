#Profile, recovery codes, delete account and reactivate 2FA (moved from server.py)
import pyotp, qrcode, base64
from io import BytesIO
from datetime import datetime, timedelta
from flask import Blueprint, render_template, redirect, url_for, request, session, flash
from werkzeug.security import generate_password_hash, check_password_hash
from extensions import mysql, rateLimiter
from security import (login_required, validEmail, emailExists, usernameExists, isPasswordValid,
                      encrypt2fa, decrypt2fa, generateRecoveryCodes, useRecoveryCode)

accountBlueprint = Blueprint("account", __name__) #not named "profile" since def profile() below would overwrite it


@accountBlueprint.route("/profile", methods=["GET", "POST"])
@rateLimiter.limit("10 per hour", methods=["POST"])
@login_required
def profile():
    if "user_id" not in session:
        return redirect(url_for("auth.login"))

    cursor = mysql.connection.cursor()
    cursor.execute("SELECT username,email, hashed_password FROM users WHERE id = %s", (session["user_id"],))
    user = cursor.fetchone()
    cursor.close()

    if not user:
        session.clear()
        return redirect(url_for("auth.login"))

    if request.method == "POST":
        username = request.form["username"].strip()
        email = request.form["email"].strip().lower()
        currentPassword = request.form["currentPassword"]
        password = request.form["password"]
        confirmPassword = request.form["confirmPassword"]

        if len(username) > 50 or len(username) < 3 or not validEmail(email) or len(email) > 255:
            flash("Invalid username or email", "danger")
            return render_template("profile.html", username=user["username"], email=user["email"])

        if not check_password_hash(user["hashed_password"], currentPassword):
            flash("Incorrect current password", "danger")
            return render_template("profile.html", username=user["username"], email=user["email"])

        if username == user["username"] and email == user["email"] and not password:
            flash("No changes made", "info")
            return render_template("profile.html", username=user["username"], email=user["email"])

        cursor = mysql.connection.cursor()
        cursor.execute("SELECT id FROM users WHERE (username = %s OR email = %s) AND id != %s", (username, email, session["user_id"]))
        existingUser = cursor.fetchone()
        cursor.close()
    

        if existingUser:
            flash("Username or email already exists", "danger")
            return render_template("profile.html", username=user["username"], email=user["email"])

        
        #Runs if the user wants to reset password
        if password:
            if password != confirmPassword:
                flash("Passwords do not match", "danger")
                return render_template("profile.html", username=user["username"], email=user["email"])

            if isPasswordValid(password) == "breached":
                flash("Password is commonly breached, try again", "danger")
                return render_template("profile.html", username=user["username"], email=user["email"])

            if isPasswordValid(password) == False:
                flash("Error, try again", "danger")
                return render_template("profile.html", username=user["username"], email=user["email"])

            if check_password_hash(user["hashed_password"], password):
                flash("New password cannot be the same as the old password", "danger")
                return render_template("profile.html", username=user["username"], email=user["email"])

        cursor = mysql.connection.cursor()

        #Updates username, email and password if the user wants to reset their password. If not, only updates username and email.
        if password:
            cursor.execute("UPDATE users SET username = %s, email = %s, hashed_password = %s, password_reset_at = NOW() WHERE id = %s", (username, email, generate_password_hash(password), session["user_id"]))
        else:
            cursor.execute("UPDATE users SET username = %s, email = %s WHERE id = %s", (username, email, session["user_id"]))
        mysql.connection.commit()
        cursor.close()
        session["username"] = username
        session["email"] = email

        flash("Profile updated", "success")
        return redirect(url_for("account.profile"))

    #Allows for username and email to stay in the form fields upon refresh.
    return render_template("profile.html", username=user["username"], email=user["email"])

#Regenerates security codes
@accountBlueprint.route("/profile/regenerateCodes", methods=["POST"])
@rateLimiter.limit("10 per hour")
@login_required
def regenerateCodes():

    cursor = mysql.connection.cursor()
    cursor.execute("SELECT hashed_password FROM users where id = %s", (session["user_id"],))
    user = cursor.fetchone()
    password = request.form["password"]

    if not user or not check_password_hash(user["hashed_password"], password):
        cursor.close()
        flash("Incorrect password", "danger")
        return redirect(url_for("account.profile"))

    codes = generateRecoveryCodes(session["user_id"])
    mysql.connection.commit()
    cursor.close()

    return render_template("recovery_codes.html", codes=codes)

#Checks all of the user's identifiable information before deleting their account permanently
#NOTE: MAKE DELETE ACCOUNT CHECK FOR USER ROLE IF THEY ARE ADMIN
@accountBlueprint.route("/profile/deleteAccount", methods=["POST"])
@rateLimiter.limit("10 per hour")
@login_required
def delete_account():
    password = request.form["password"]
    email = request.form["email"].strip().lower()
    totpCode = request.form["totpCode"].strip()
    recoveryCode = request.form["recoveryCode"].strip()
    confirmText = request.form["confirmText"].strip()
    understand = request.form.get("understand")
    normalisation = recoveryCode.replace("-", "").replace(" ", "").upper() #Accepts code formats: XXXX-XXXX, xxxx-xxxx, XXXX XXXX and xxxx xxxx

    if len(password) > 128 or len(email) > 255 or len(totpCode) > 6 or len(normalisation) > 8:
        flash("Invalid input", "danger")
        return redirect(url_for("account.profile"))

    correctRecoveryCode = normalisation[:4] + "-" + normalisation[4:]
    cursor = mysql.connection.cursor()
    cursor.execute("SELECT id, email, hashed_password, twofa_secret FROM users WHERE id = %s", (session["user_id"],))
    user = cursor.fetchone()

    if not user:
        cursor.close()
        session.clear()
        return redirect(url_for("auth.login"))

    cursor.execute("SELECT code_hash FROM recovery_codes WHERE user_id = %s", (session["user_id"],))
    rows = cursor.fetchall()

    #Checks used to verify the user's information
    verifyPassword = check_password_hash(user["hashed_password"], password)
    verifyEmail = user["email"] == email
    verifyTOTP = pyotp.TOTP(decrypt2fa(user["twofa_secret"])).verify(totpCode, valid_window=1) #Allows for a 30 second window before and after the current time to account for clock drift
    verifyRecoveryCode = any(check_password_hash(row["code_hash"], correctRecoveryCode) for row in rows)

    if not (verifyPassword and verifyEmail and verifyTOTP and verifyRecoveryCode and confirmText == "DELETE" and understand == "confirmed"):
        cursor.close()
        flash("Not all fields were valid. Please try again to delete the account.", "danger")
        return redirect(url_for("account.profile"))

    cursor.execute("DELETE FROM users WHERE id = %s", (session["user_id"],))
    mysql.connection.commit()
    cursor.close()
    session.clear()
    flash("Account deleted successfully", "success")
    return redirect(url_for("home"))


#Re-check the user before allowing them to reactivate 2FA
@accountBlueprint.route("/profile/reactivate2fa", methods=["GET", "POST"])
@rateLimiter.limit("10 per hour", methods=["POST"])
@login_required
def reactivate2fa():
    if request.method == "POST":
        password = request.form["password"]
        totpCode = request.form["totpCode"].strip()
        recoveryCode = request.form["recoveryCode"].strip()
        normalisation = recoveryCode.replace("-", "").replace(" ", "").upper() #Accepts code formats: XXXX-XXXX, xxxx-xxxx, XXXX XXXX and xxxx xxxx

        if len(password) > 128 or len(totpCode) > 6 or len(normalisation) > 8:
            flash("Invalid input", "danger")
            return redirect(url_for("account.reactivate2fa"))

        cursor = mysql.connection.cursor()
        cursor.execute("SELECT id, hashed_password, twofa_secret FROM users WHERE id = %s", (session["user_id"],))
        user = cursor.fetchone()

        if not user:
            cursor.close()
            session.clear()
            return redirect(url_for("auth.login"))

        verifyPassword = check_password_hash(user["hashed_password"], password)
        verifyTOTP = pyotp.TOTP(decrypt2fa(user["twofa_secret"])).verify(totpCode, valid_window=1) #Allows for a 30 second window before and after the current time to account for clock drift
        verifyRecoveryCode = False
        if normalisation:
            correctRecoveryCode = normalisation[:4] + "-" + normalisation[4:]
            cursor.execute("SELECT code_hash FROM recovery_codes WHERE user_id = %s", (session["user_id"],))
            rows = cursor.fetchall()
            verifyRecoveryCode = any(check_password_hash(row["code_hash"], correctRecoveryCode) for row in rows)

        cursor.close()

        #Gives the user the choice of using a TOTP code OR a recovery code 
        if not (verifyPassword and (verifyTOTP or verifyRecoveryCode)):
            flash("Not all fields were valid. Please try again to reactivate 2FA.", "danger")
            return redirect(url_for("account.reactivate2fa"))

        #Temporary details to identify the user and allow them to reactivate 2FA
        session["temp2FASecret"] = encrypt2fa(pyotp.random_base32())
        session["temp2FAExpiry"] = (datetime.now()+timedelta(minutes=15)).timestamp() #Gives the user 15 minutes to reactivate 2FA before expiring the session.
        return redirect(url_for("account.reactivate2fa_confirm"))

#Show the new QR code and replace the old secret once  the user proves their identity on the new device
@accountBlueprint.route("/profile/reactivate2fa/confirm", methods=["GET","POST"])
@rateLimiter.limit("10 per hour", methods=["POST"])
@login_required
def reactivate2fa_confirm():
    if "temp2FASecret" not in session or datetime.now().timestamp() > session.get("temp2FAExpiry",0):
        session.clear()
        flash("Re-activation expired. Current authenticator still works.", "warning")
        return redirect(url_for("account.profile"))

    secret = decrypt2fa(session["temp2FASecret"])

    if request.method == "POST":
        code = request.form["code"].strip()


        if len(code) == 6 and pyotp.TOTP(secret).verify(code, valid_window=1):
            cursor = mysql.connection.cursor()
            cursor.execute("UPDATE users SET twofa_secret = %s WHERE id = %s", (session["temp2FASecret"], session["user_id"])) #Secret is still encrypted
            mysql.connection.commit()
            cursor.close()
            session.pop("temp2FASecret", None)
            session.pop("temp2FAExpiry", None)
            flash("Authenticator secret updated. Your old authenticator will no longer work, so remove it from your old device (if you still have it)", "success")
            return redirect(url_for("account.profile"))

        flash("Invalid code. Try again", "danger")


    cursor = mysql.connection.cursor()
    cursor.execute("SELECT email FROM users WHERE id = %s", (session["user_id"],))
    user = cursor.fetchone()
    cursor.close()

    if not user:
        session.clear()
        return redirect(url_for("auth.login"))

    uri = pyotp.totp.TOTP(secret).provisioning_uri(name=user["email"], issuer_name="DontHackMe")
    img = qrcode.make(uri)
    buf = BytesIO()
    img.save(buf, format="PNG")
    qr_b64 = base64.b64encode(buf.getvalue()).decode()

    return render_template("reactivate_2fa.html", qr_code=qr_b64, secret=secret)
    