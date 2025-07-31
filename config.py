import os

# Flask settings
SECRET_KEY = 'eventhub-secret-key'
SESSION_TYPE = "filesystem"

# SQLAlchemy settings (used by Flask-SQLAlchemy)
SQLALCHEMY_DATABASE_URI = "mysql+pymysql://root:@127.0.0.1/eventhub"
SQLALCHEMY_TRACK_MODIFICATIONS = False


MYSQL_DB = 'eventhub'


MYSQL_HOST = 'localhost'
MYSQL_USER = 'root'
MYSQL_PASSWORD = ''
MYSQL_DB = 'eventhub'
MYSQL_UNIX_SOCKET = '/opt/lampp/var/mysql/mysql.sock'
