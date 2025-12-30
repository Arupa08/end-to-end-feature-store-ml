"""
Training script to build a classification model from the feature store.

Reads features from DynamoDB, trains a logistic regression model,
and saves it to disk.
"""

import argparse
import json
import os
import sys
from datetime import datetime, timedelta
import boto3
import pandas as pd
import joblib
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import train_test_split
from sklearn.metrics import accuracy_score, precision_score, recall_score, roc_auc_score


# Configuration
DYNAMODB_TABLE = os.getenv("DYNAMODB_TABLE", "user_features")
AWS_REGION = os.getenv("AWS_REGION", "us-east-1")
MODEL_OUTPUT_PATH = "model.pkl"

FEATURE_COLUMNS = [
    "page_views",
    "session_duration_sec",
    "num_clicks",
    "avg_clicks_per_page"
]
LABEL_COLUMN = "converted"


def validate_date(date_str):
    """Validate date string is in YYYY-MM-DD format."""
    try:
        datetime.strptime(date_str, "%Y-%m-%d")
        return True
    except ValueError:
        return False


def generate_date_range(start_date, end_date):
    """Generate list of dates between start and end (inclusive)."""
    start = datetime.strptime(start_date, "%Y-%m-%d")
    end = datetime.strptime(end_date, "%Y-%m-%d")
    
    if start > end:
        print("Error: start_date must be before or equal to end_date")
        return None
    
    dates = []
    current = start
    while current <= end:
        dates.append(current.strftime("%Y-%m-%d"))
        current += timedelta(days=1)
    
    return dates


def read_features_from_dynamodb(table_name, dates):
    """
    Read features from DynamoDB for given dates.
    
    Returns list of feature records.
    """
    dynamodb = boto3.resource("dynamodb", region_name=AWS_REGION)
    table = dynamodb.Table(table_name)
    
    all_records = []
    
    for date in dates:
        try:
            response = table.scan(
                FilterExpression="date = :date_val",
                ExpressionAttributeValues={":date_val": date}
            )
            items = response.get("Items", [])
            all_records.extend(items)
            
            # Handle pagination if results exceed 1MB
            while "LastEvaluatedKey" in response:
                response = table.scan(
                    FilterExpression="date = :date_val",
                    ExpressionAttributeValues={":date_val": date},
                    ExclusiveStartKey=response["LastEvaluatedKey"]
                )
                all_records.extend(response.get("Items", []))
            
            print(f"Retrieved {len(items)} records for date {date}")
            
        except Exception as e:
            print(f"Error reading features for date {date}: {e}")
    
    print(f"Total records retrieved: {len(all_records)}")
    return all_records


def build_dataframe(records):
    """
    Convert DynamoDB records to pandas DataFrame.
    
    Returns DataFrame with feature columns and label.
    """
    if not records:
        return None
    
    df = pd.DataFrame(records)
    
    # Check required columns exist
    required_cols = FEATURE_COLUMNS + [LABEL_COLUMN]
    missing_cols = [col for col in required_cols if col not in df.columns]
    if missing_cols:
        print(f"Error: Missing required columns: {missing_cols}")
        return None
    
    # Convert to numeric types
    for col in FEATURE_COLUMNS:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df[LABEL_COLUMN] = pd.to_numeric(df[LABEL_COLUMN], errors="coerce")
    
    # Remove rows with any missing values
    initial_rows = len(df)
    df = df.dropna(subset=required_cols)
    removed_rows = initial_rows - len(df)
    
    if removed_rows > 0:
        print(f"Removed {removed_rows} rows with missing values")
    
    return df


def train_model(df):
    """
    Train logistic regression model.
    
    Returns trained model and evaluation metrics.
    """
    X = df[FEATURE_COLUMNS]
    y = df[LABEL_COLUMN]
    
    # Check class distribution
    class_counts = y.value_counts()
    print(f"Class distribution: {class_counts.to_dict()}")
    
    if len(class_counts) < 2:
        print("Error: Only one class present in data. Cannot train model.")
        return None, None
    
    # Split data
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=42, stratify=y
    )
    
    print(f"Training set size: {len(X_train)}")
    print(f"Test set size: {len(X_test)}")
    
    # Train model
    model = LogisticRegression(random_state=42, max_iter=1000)
    model.fit(X_train, y_train)
    
    # Evaluate
    y_pred = model.predict(X_test)
    y_pred_proba = model.predict_proba(X_test)[:, 1]
    
    metrics = {
        "accuracy": accuracy_score(y_test, y_pred),
        "precision": precision_score(y_test, y_pred),
        "recall": recall_score(y_test, y_pred),
        "roc_auc": roc_auc_score(y_test, y_pred_proba)
    }
    
    print("\nModel Performance:")
    for metric_name, value in metrics.items():
        print(f"  {metric_name}: {value:.4f}")
    
    return model, metrics


def save_model(model, output_path):
    """Save trained model to disk."""
    try:
        joblib.dump(model, output_path)
        print(f"\nModel saved to {output_path}")
        return True
    except Exception as e:
        print(f"Error saving model: {e}")
        return False


def main():
    parser = argparse.ArgumentParser(
        description="Train classification model from feature store"
    )
    parser.add_argument(
        "--start-date",
        required=True,
        help="Start date for training data in YYYY-MM-DD format"
    )
    parser.add_argument(
        "--end-date",
        required=True,
        help="End date for training data in YYYY-MM-DD format"
    )
    parser.add_argument(
        "--table",
        default=DYNAMODB_TABLE,
        help=f"DynamoDB table name (default: {DYNAMODB_TABLE})"
    )
    parser.add_argument(
        "--output",
        default=MODEL_OUTPUT_PATH,
        help=f"Output path for trained model (default: {MODEL_OUTPUT_PATH})"
    )
    
    args = parser.parse_args()
    
    # Validate dates
    if not validate_date(args.start_date):
        print(f"Error: Invalid start_date format '{args.start_date}'. Expected YYYY-MM-DD")
        sys.exit(1)
    
    if not validate_date(args.end_date):
        print(f"Error: Invalid end_date format '{args.end_date}'. Expected YYYY-MM-DD")
        sys.exit(1)
    
    # Generate date range
    dates = generate_date_range(args.start_date, args.end_date)
    if not dates:
        sys.exit(1)
    
    print(f"Training model using data from {args.start_date} to {args.end_date}")
    print(f"Total days: {len(dates)}")
    
    # Read features from DynamoDB
    records = read_features_from_dynamodb(args.table, dates)
    if not records:
        print("No features found in DynamoDB. Exiting.")
        sys.exit(1)
    
    # Build DataFrame
    df = build_dataframe(records)
    if df is None or df.empty:
        print("No valid training data available. Exiting.")
        sys.exit(1)
    
    print(f"\nFinal training dataset: {len(df)} rows")
    
    # Train model
    model, metrics = train_model(df)
    if model is None:
        print("Model training failed. Exiting.")
        sys.exit(1)
    
    # Save model
    success = save_model(model, args.output)
    if not success:
        sys.exit(1)
    
    # Save metrics
    metrics_path = args.output.replace(".pkl", "_metrics.json")
    with open(metrics_path, "w") as f:
        json.dump(metrics, f)
    print(f"Metrics saved to {metrics_path}")
    
    print("\nTraining completed successfully")


if __name__ == "__main__":
    main()