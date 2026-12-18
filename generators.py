#Password Generator
#Joining strings https://stackoverflow.com/questions/3854692/generate-password-in-python

#Password and passphrase generators, NIST SP800-63B-4 (moved from server.py)
import string, secrets


# #
# PASSWORD / PASSPHRASE GENERATOR (NIST SP800-63B-4 GUIDELINES) (no complexity guidelines, minimum 15 characters, maximum 128 characters and CSPRNG numbers/word choice)
# #  
#Grabs all of the words from the eff 2016 wordlist to turn into passphrases
wordlist = []
with open("data/eff_large_wordlist.txt") as eff:
    for line in eff:
        if line.strip() != "":
            num, phrase = line.split()
            wordlist.append(phrase)

upperChar = string.ascii_uppercase
lowerChar = string.ascii_lowercase
digits = string.digits
symbols = "#@!%$&^*()?_"


def generatePassphrase(wordCount, capitalize, number):
    if wordCount < 5:
        wordCount = 5
    if wordCount > 10:
        wordCount = 10

    words = []
    for _ in range(wordCount):
        word = secrets.choice(wordlist)
        if capitalize:
            word = word.capitalize()

        words.append(word)

    #Adds a number to the end of a random word
    if number:
        index = secrets.randbelow(len(words))
        words[index] = words[index] + secrets.choice(digits)
    

    return "-".join(words)
    

def generatePassword(length, upperChar, lowerChar, digits, symbols):
    if length < 15:
        length = 15
    if length > 128:
        length = 128


    password = ""

    if upperChar:
        password = password+string.ascii_uppercase

    if lowerChar:
        password = password+string.ascii_lowercase

    if digits:
        password = password+string.digits

    if symbols: 
        password = password+"#@!%$&^*()?_"

    if password == "":
        password = string.ascii_letters

    return "".join(secrets.choice(password) for _ in range (length))

