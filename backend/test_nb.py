import requests

url = "http://127.0.0.1:8000/notebooks"
headers = {
    "Content-Type": "application/json",
    "Authorization": "Bearer DEMO_USER_TOKEN"
}
data = {
    "title": "Test Notebook",
    "domain": "Computer Science"
}

try:
    response = requests.post(url, json=data, headers=headers)
    print(f"Status Code: {response.status_code}")
    print(f"Response Body: {response.text}")
except Exception as e:
    print(f"Error: {e}")
