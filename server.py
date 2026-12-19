#Sources
#CSRFProtection:
#https://flask-wtf.readthedocs.io/en/latest/csrf/

#Rate Limiting
#https://flask-limiter.readthedocs.io/en/stable/
#https://flask-limiter.readthedocs.io/en/stable/api.html#flask_limiter.Limiter.params.key_func Suggestions for limits


#Database:
#https://www.geeksforgeeks.org/python/flask-app-configuation/app

#Disabling Cache / hiding sensitive data
#https://stackoverflow.com/questions/34066804/disabling-caching-in-flask

#Exception Handling
#CSRF Errors https://flask-wtf.readthedocs.io/en/latest/csrf/

#Creating separate files to hold each functionality
#https://flask.palletsprojects.com/en/stable/blueprints/
#https://www.geeksforgeeks.org/python/flask-blueprints/

#Forgot / Reset Password
#https://medium.com/@khalidnoori568/how-to-build-a-password-reset-email-system-in-python-step-by-step-guide-2ec4d89eaad3

#Register / Login Forms
#Register https://www.geeksforgeeks.org/python/login-and-registration-project-using-flask-and-mysql/
#Blocklist for commonly breached passwords (NIST): https://github.com/vlhomme/list-of-most-common-password/blob/master/passwords.json

#Two Factor Authentication
#https://www.freecodecamp.org/news/how-to-implement-two-factor-authentication-in-your-flask-app/
#Retrieve latest user id for 2FA verification https://stackoverflow.com/questions/26782746/how-to-get-the-last-row-id-on-update
#Recovery codes / expiring 2FA verification https://dev.to/ayinedjimi-consultants/implementing-totp-two-factor-authentication-from-scratch-in-python-4j9 + https://stackoverflow.com/questions/53443959/set-a-python-program-to-expire-after-a-certain-number-of-days
#Counting remaining rows https://stackoverflow.com/questions/68534871/counting-all-records-in-table-and-putting-it-into-a-variable-inside-mysql-itself
#Guidelines RFC 6238 https://www.rfc-editor.org/info/rfc6238/


#Input Validation / Enumeration:
#OWASP REGEX: https://community.owasp.org/OWASP_Validation_Regex_Repository

#Password Policies
#CSPRNG: https://docs.python.org/3/library/secrets.html
#https://www.geeksforgeeks.org/python/create-a-random-password-generator-using-python/
#https://stackoverflow.com/questions/9264033/how-to-insert-value-in-input-with-javascript
#https://bitwarden.com/passphrase-generator/
#https://codereview.stackexchange.com/questions/216128/generate-eff-diceware-passwords-with-python
#https://www.geeksforgeeks.org/python/secrets-python-module-generate-secure-random-numbers/



import os, werkzeug
from datetime import timedelta
from flask import Flask, render_template, redirect, url_for, request, flash
from flask_wtf.csrf import CSRFError
from dotenv import load_dotenv
from scenarios import scenarioNames

load_dotenv(override=True) #before the imports below, because security.py and scenarios.py read .env

from extensions import mysql, csrf, rateLimiter
from routes.tools import toolsBlueprint
from routes.learning import learningBlueprint
from routes.account import accountBlueprint
from routes.auth import authBlueprint

app = Flask(__name__, template_folder='templates')

#Jinja globals: every template can use scenarioNames without each route passing it
#https://jinja.palletsprojects.com/en/stable/api/#the-global-namespace
app.jinja_env.globals["scenarioNames"] = scenarioNames
app.config['MYSQL_HOST'] = os.getenv('MYSQL_HOST')
app.config['MYSQL_USER'] = os.getenv('MYSQL_USER')
app.config['MYSQL_PASSWORD'] = os.getenv('MYSQL_PASSWORD')
app.config['MYSQL_DB'] = os.getenv('MYSQL_DB')
app.config['MYSQL_PORT'] = int(os.getenv('MYSQL_PORT'))
app.config["MYSQL_CHARSET"] = os.getenv("MYSQL_CHARSET") 
app.config['MYSQL_CURSORCLASS'] = 'DictCursor'
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(minutes=15)
app.config['UPLOAD_FOLDER'] = os.path.join(app.root_path, 'static/uploads')
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
app.secret_key = os.getenv("SECRET_KEY") 
app.config["RATELIMIT_ENABLED"] = True

#reading the config from app functionality

#EXTENSIONS.PY
csrf.init_app(app)
mysql.init_app(app)
rateLimiter.init_app(app)

#Each blueprint is a group of routes in routes/
#TOOLS.PY
app.register_blueprint(toolsBlueprint) #no url_prefix, so the URLs stay the same

#LEARNING.PY
app.register_blueprint(learningBlueprint)

#ACCOUNT.PY
app.register_blueprint(accountBlueprint)

#AUTH.PY
app.register_blueprint(authBlueprint)



#Prevents user from clicking the Back button on the browser to see previous, sensitive information (Disables cache)
@app.after_request
def add_headers(response):
    if request.endpoint != "static":
        response.headers["Cache-Control"] = "no-store, no-cache" 
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response

#Default route
@app.route("/")
def home():
    return render_template("landing_page.html")

# #
# EXCEPTION HANDLING FUNCTIONS 
# # 

#NOTE: ADD IN CODE 403 FOR ROLE NOT PERMITTED WHEN DOING RBAC
#Exceeding rate limit: 429 Too Many Requests
@app.errorhandler(werkzeug.exceptions.TooManyRequests)
def handle_rate_limit(e):
    return "429 Too Many Requests, try again later",429

#404 Page not found
@app.errorhandler(werkzeug.exceptions.NotFound)
def handle_notfound_request(e):
    return "404 Page Not Found",404


#500 Internal Server Error
@app.errorhandler(werkzeug.exceptions.InternalServerError)
def handle_server_error(e):
   return "500 Internal Server Error",500


#Catch bad requests / CSRF errors
@app.errorhandler(CSRFError)
def handle_csrf_error(e):
    flash(e.description, "warning")
    return redirect(request.referrer or url_for("home"))

#makes it so that it only runs the app when executed
if __name__ == "__main__":
    app.run(debug=False, host = "0.0.0.0", port=5000) 