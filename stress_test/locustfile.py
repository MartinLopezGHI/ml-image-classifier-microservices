from typing import Optional

import requests
from locust import HttpUser, between, task

API_BASE_URL = "http://localhost:8000"


def login(username: str, password: str) -> Optional[str]:
    """This function calls the login endpoint of the API to authenticate the user and get a token.

    Args:
        username (str): email of the user
        password (str): password of the user

    Returns:
        Optional[str]: token if login is successful, None otherwise
    """
    url = f"{API_BASE_URL}/login"
    headers = {
        "accept": "application/json",
        "Content-Type": "application/x-www-form-urlencoded",
    }
    data = {
        "grant_type": "",
        "username": username,
        "password": password,
        "scope": "",
        "client_id": "",
        "client_secret": "",
    }
    response = requests.post(url, headers=headers, data=data)
    if response.status_code == 200:
        return response.json()["access_token"]
    else:
        return None


class APIUser(HttpUser):
    wait_time = between(1, 5)

    def on_start(self):
        """Called once per simulated user when it starts.
        We log in here so the token is reused across all the
        user's requests, instead of logging in on every task."""
        self.token = login("admin@example.com", "admin")
        self.headers = {"Authorization": f"Bearer {self.token}"}

    @task(1)
    def index(self):
        """Stress test for the index endpoint (API docs page)."""
        self.client.get("/docs")

    @task(3)
    def predict(self):
        """Stress test for the predict endpoint: uploads an image
        and waits for the model prediction."""
        files = [("file", ("dog.jpeg", open("dog.jpeg", "rb"), "image/jpeg"))]
        self.client.post(
            "/model/predict",
            headers=self.headers,
            files=files,
        )
