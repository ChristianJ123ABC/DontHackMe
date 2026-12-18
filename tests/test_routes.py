#ROUTE TESTS: check the app behaves the same before and after splitting server.py into blueprints

#Sources:
#Flask testing (test_client, checking responses): https://flask.palletsprojects.com/en/stable/testing/
#Flask API (url_map, view_functions): https://flask.palletsprojects.com/en/stable/api/
#Werkzeug routing (Rule.rule, iter_rules): https://werkzeug.palletsprojects.com/en/stable/routing/
#Werkzeug test responses (status_code, headers): https://werkzeug.palletsprojects.com/en/stable/test/
#pytest assert and failure messages: https://docs.pytest.org/en/stable/how-to/assert.html
#pytest "pythonpath" setting (lets tests import server.py from the root folder): https://docs.pytest.org/en/stable/reference/reference.html#confval-pythonpath
#Python re.findall: https://docs.python.org/3/library/re.html#re.findall
#Python os.listdir: https://docs.python.org/3/library/os.html#os.listdir

import os, re
from server import app

#Every URL the app has
expectedUrls = [
    "/", "/register", "/register/2fa", "/login", "/login/2fa", "/recovery",
    "/forgot-password", "/reset-password", "/logout",
    "/profile", "/profile/regenerateCodes", "/profile/deleteAccount",
    "/profile/reactivate2fa", "/profile/reactivate2fa/confirm",
    "/password_generator", "/generate",
    "/dashboard", "/modules", "/modules/<slug>", "/modules/<slug>/test",
    "/test/<testId>", "/test/<testId>/results",
    "/static/<path:filename>",
]

#Pages anyone can open
publicPages = ["/", "/login", "/register", "/password_generator", "/forgot-password"]

#Pages that need a login. A logged out user is sent to /login
loginPages = ["/dashboard", "/modules", "/modules/social-engineering-and-phishing",
              "/profile", "/profile/reactivate2fa", "/profile/reactivate2fa/confirm",
              "/test/1", "/test/1/results"]

#Pages that need an earlier step (2FA, password reset). A logged out user is sent away
stepPages = ["/register/2fa", "/login/2fa", "/recovery", "/reset-password"]

#URLs before the split
def testUrlsUnchanged():
    urls = sorted(rule.rule for rule in app.url_map.iter_rules()) #holds every route flask knows about (rule.rule is URL text e.g. /modules/<slug>)
    assert urls == sorted(expectedUrls)

#Check if the pages still load after the split
def testPublicPagesLoad():
    client = app.test_client() #fake browswer
    for page in publicPages:
        assert client.get(page).status_code == 200, page

#protected pages still send logged out users to login page
def testLoginPagesRedirectToLogin():
    client = app.test_client()
    for page in loginPages:
        response = client.get(page)
        assert response.status_code == 302, page
        assert response.headers["Location"].endswith("/login"), page

#pages that need an earlier step send users away when the step isn't done
def testStepPagesRedirect():
    client = app.test_client()
    for page in stepPages:
        assert client.get(page).status_code == 302, page

#Every route name used in the code matches a real route (e.g. url_for, request.endpoint)
#After the split, a missed rename ("login" instead of "auth.login") fails here instead of crashing a page
def testEveryRouteNameExists():

    #Searches every template and .py file in the root and routes/
    files = [os.path.join("templates", name) for name in os.listdir("templates")]
    files += [name for name in os.listdir(".") if name.endswith(".py")]
    if os.path.isdir("routes"):
        files += [os.path.join("routes", name) for name in os.listdir("routes") if name.endswith(".py")]

    missing = []
    for file in files:
        with open(file, encoding="utf-8") as handle:
            text = handle.read()

        #Finds the name inside url_for("name") or url_for("name", x) or request.endpoint == 'name'
        names = re.findall(r"url_for\(\s*['\"]([\w.]+)['\"]", text)
        names += re.findall(r"request\.endpoint\s*==\s*['\"]([\w.]+)['\"]", text)

        #app.view_functions holds every real routes name (static, home, auth.login, etc)
        for name in names:
            if name not in app.view_functions:
                missing.append(file + ": " + name)

    #prints the missing / fake names. Empty means every name is real (used for debugging / finding the name to fix)
    assert missing == [], missing