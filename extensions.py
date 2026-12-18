
#Flask extensions are created here without the app, then connected in server.py with init_app().
#route files import them from here. 
from flask_mysqldb import MySQL
from flask_wtf.csrf import CSRFProtect
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

mysql = MySQL()
csrf = CSRFProtect() #Used to prove the user is real and not a bot.
rateLimiter = Limiter(get_remote_address, storage_uri="memory://")