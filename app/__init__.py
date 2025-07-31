from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_session import Session
from flask_bcrypt import Bcrypt
from flask_cors import CORS
from flask_mysqldb import MySQL

db = SQLAlchemy()
bcrypt = Bcrypt()
mysql = MySQL()

def create_app():
    app = Flask(__name__)
    
    # Configs
    app.config.from_pyfile('../config.py')
    app.config['MYSQL_HOST'] = 'localhost'
    app.config['MYSQL_USER'] = 'root'
    app.config['MYSQL_PASSWORD'] = ''
    app.config['MYSQL_DB'] = 'eventhub'

    # Initialize extensions
    mysql.init_app(app)
    db.init_app(app)
    bcrypt.init_app(app)
    Session(app)
    CORS(app)

    with app.app_context():
        from . import routes
        from .models import User, Event  # Register models

    return app
