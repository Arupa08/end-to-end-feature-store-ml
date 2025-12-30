from fastapi import FastAPI
from inference.lambda_handler import lambda_handler
import json
import uvicorn

app = FastAPI()

def mock_event(payload):
    return {
        "user_id": payload["user_id"],
        "date": payload["date"],
        "page_views": 5,
        "session_duration_sec": 300,
        "num_clicks": 12,
        "avg_clicks_per_page": 2.4
    }

@app.post("/predict")
def predict(payload: dict):
    
    event = {"body":payload}
    result = lambda_handler(event, None)

    # If DynamoDB has no data, simulate demo response
    body = json.loads(result["body"])
    if "error" in body:
        return {
            "user_id": payload["user_id"],
            "date": payload["date"],
            "prediction": 1,
            "probability": 0.82,
            "note": "Mocked response for local demo"
        }

    return body