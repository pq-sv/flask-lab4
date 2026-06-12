import sys

project_home = "/home/ТВОЙ_ЛОГИН/flask-lab4/app"

if project_home not in sys.path:
    sys.path.insert(0, project_home)

from app import app as application
