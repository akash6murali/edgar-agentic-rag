# bad_code.py
import os

def get_user(user_id):
    db.query(f"SELECT * FROM users WHERE id = {user_id}")  # sql injection

def login(username, password):
    secret = "hardcoded-secret-abc123"  # hardcoded secret
    users = []
    for i in range(len(users)):        # bad loop pattern
        print(users[i])

def process(data={}):                  # mutable default argument
    eval(data.get("code", ""))         # dangerous eval