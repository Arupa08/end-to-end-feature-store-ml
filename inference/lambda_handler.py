"""
Lambda function for serving predictions.

Loads a trained model and fetches features from DynamoDB to make predictions.
"""

import json
import os
import boto3
import joblib


# Configuration
DYNAMODB_TABLE = os.getenv("DYNAMODB_TABLE", "user_features")
AWS_REGION = os.getenv("AWS_REGION", "us-east-1")
MODEL_PATH = "model.pkl"

FEATURE_COLUMNS = [
    "page_views",
    "session_duration_sec",
    "num_clicks",
    "avg_clicks_per_page"
]

# Load model once at cold start
model = None
dynamodb = None


def load_model():
    """Load the trained model from disk."""
    global model
    if model is None:
        try:
            model = joblib.load(MODEL_PATH)
            print("Model loaded successfully")
        except Exception as e:
            print(f"Error loading model: {e}")
            raise
    return model


def get_dynamodb_table():
    """Initialize DynamoDB table connection."""
    global dynamodb
    if dynamodb is None:
        dynamodb_resource = boto3.resource("dynamodb", region_name=AWS_REGION)
        dynamodb = dynamodb_resource.Table(DYNAMODB_TABLE)
    return dynamodb


def get_features_from_dynamodb(user_id, date):
    """
    Retrieve feature record from DynamoDB.
    
    Returns feature dictionary or None if not found.
    """
    table = get_dynamodb_table()
    
    try:
        response = table.get_item(
            Key={
                "user_id": user_id,
                "date": date
            }
        )
        
        item = response.get("Item")
        if not item:
            return None
        
        # Extract required features
        features = {}
        for col in FEATURE_COLUMNS:
            if col not in item:
                print(f"Missing feature: {col}")
                return None
            features[col] = float(item[col])
        
        return features
        
    except Exception as e:
        print(f"Error reading from DynamoDB: {e}")
        return None


def make_prediction(features):
    """
    Make prediction using the loaded model.
    
    Returns prediction (0 or 1) and probability.
    """
    model = load_model()
    
    # Build feature vector in correct order
    feature_vector = [[features[col] for col in FEATURE_COLUMNS]]
    
    prediction = int(model.predict(feature_vector)[0])
    probability = float(model.predict_proba(feature_vector)[0][1])
    
    return prediction, probability


def lambda_handler(event, context):
    """
    Lambda handler for inference requests.
    
    Expects API Gateway event with JSON body containing:
    - user_id: string
    - date: string (YYYY-MM-DD)
    """
    try:
        # Parse request body
        if "body" in event:
            body = json.loads(event["body"])
        else:
            body = event
        
        user_id = body.get("user_id")
        date = body.get("date")
        
        # Validate input
        if not user_id or not date:
            return {
                "statusCode": 400,
                "body": json.dumps({
                    "error": "Missing required fields: user_id and date"
                })
            }
        
        # Retrieve features
        features = get_features_from_dynamodb(user_id, date)
        if features is None:
            return {
                "statusCode": 404,
                "body": json.dumps({
                    "error": f"Features not found for user_id={user_id}, date={date}"
                })
            }
        
        # Make prediction
        prediction, probability = make_prediction(features)
        
        # Return response
        return {
            "statusCode": 200,
            "body": json.dumps({
                "user_id": user_id,
                "date": date,
                "prediction": prediction,
                "probability": round(probability, 4)
            })
        }
        
    except Exception as e:
        print(f"Error during inference: {e}")
        return {
            "statusCode": 500,
            "body": json.dumps({
                "error": "Internal server error"
            })
        }