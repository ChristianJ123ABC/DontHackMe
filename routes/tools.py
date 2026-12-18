
#routes/tools.py: password and passphrase generator pages (moved from server.py)
from flask import Blueprint, render_template, request
from generators import generatePassword, generatePassphrase

toolsBlueprint = Blueprint("tools", __name__) #put "tools." in front of each route name (url_for("tools.generate"))

@toolsBlueprint.route("/password_generator")
def password_generator():

    #Used to display a specific generator
    mode = request.args.get("mode")
    if mode != "passphrase":
        mode = "password"
    return render_template("password_generator.html", mode = mode)

@toolsBlueprint.route("/generate", methods=["POST"])
def generate():
    mode = request.form["mode"]
    if mode != "passphrase":
        mode = "password"

    upperChar = request.form.get("upperChar")
    lowerChar = request.form.get("lowerChar")
    digits = request.form.get("digits")
    symbols = request.form.get("symbols")
    capitalize = request.form.get("capitalize")
    number = request.form.get("number")


    if mode == "password":
        try:
            length = int(request.form["length"])
        except ValueError:
            length = 15 

        password = generatePassword(length, upperChar, lowerChar, digits, symbols)

    else:
        try:
            words = int(request.form["words"])
        except ValueError:
            words = 5
            
        password = generatePassphrase(words, capitalize, number)

    #x = x is used to keep persistent checkbox marked via jinja template
    return render_template("password_generator.html", password=password, mode=mode, upperChar=upperChar, lowerChar=lowerChar, digits=digits, symbols=symbols, capitalize=capitalize, number=number) 
