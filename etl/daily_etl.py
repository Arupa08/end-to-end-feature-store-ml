"""
Daily ETL script to compute features from raw S3 data and store in DynamoDB.

Reads a single day's CSV file from S3, computes features, and writes to the feature store.
Designed to be run once per day via scheduled trigger.
"""

import argparse
import os
import sys
from datetime import datetime
import boto3
import pandas as pd
from io import StringIO


# Configuration
# Defaults are fine for a take-home task; can be overridden via environment variables
S3_BUCKET = os.getenv("S3_BUCKET", "ml-pipeline-bucket")
S3_RAW_PREFIX = "raw"
DYNAMODB_TABLE = os.getenv("DYNAMODB_TABLE", "user_features")
AWS_REGION = os.getenv("AWS_REGION", "us-east-1")


def validate_date(date_str):
    """Validate date string is in YYYY-MM-DD format."""
    try:
        datetime.strptime(date_str, "%Y-%m-%d")
        return True
    except ValueError:
        return False


def read_raw_data_from_s3(bucket, date_str):
    """
    Read raw CSV data from S3 for a given date.
    
    Expected S3 path: s3://{bucket}/raw/{date}.csv
    Returns pandas DataFrame or None if file doesn't exist.
    """
    s3_key = f"{S3_RAW_PREFIX}/{date_str}.csv"
    s3_client = boto3.client("s3", region_name=AWS_REGION)
    
    try:
        response = s3_client.get_object(Bucket=bucket, Key=s3_key)
        csv_content = response["Body"].read().decode("utf-8")
        df = pd.read_csv(StringIO(csv_content))
        print(f"Successfully read {len(df)} rows from s3://{bucket}/{s3_key}")
        return df
    except s3_client.exceptions.NoSuchKey:
        print(f"Error: File not found at s3://{bucket}/{s3_key}")
        return None
    except Exception as e:
        print(f"Error reading from S3: {e}")
        return None


def validate_raw_data(df):
    """
    Validate that required columns exist and contain valid data.
    
    Returns cleaned DataFrame with invalid rows removed.
    """
    required_columns = [
        "user_id",
        "timestamp",
        "page_views",
        "session_duration_sec",
        "num_clicks",
        "converted"
    ]
    
    # Check all required columns exist
    missing_cols = [col for col in required_columns if col not in df.columns]
    if missing_cols:
        print(f"Error: Missing required columns: {missing_cols}")
        return None
    
    initial_rows = len(df)
    
    # Remove rows with missing user_id
    df = df[df["user_id"].notna()].copy()
    
    # Convert numeric columns, coercing invalid values to NaN
    numeric_cols = ["page_views", "session_duration_sec", "num_clicks", "converted"]
    for col in numeric_cols:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    
    # Remove rows where any numeric column is NaN after conversion
    df = df.dropna(subset=numeric_cols)
    
    # Remove rows with invalid business logic values
    df = df[df["page_views"] > 0]
    df = df[df["session_duration_sec"] >= 0]
    df = df[df["num_clicks"] >= 0]
    df = df[df["converted"].isin([0, 1])]
    
    removed_rows = initial_rows - len(df)
    if removed_rows > 0:
        print(f"Removed {removed_rows} invalid rows during validation")
    
    return df


def compute_features(df, date_str):
    """
    Compute features for each user.
    
    Takes the most recent record per user if duplicates exist.
    Returns list of feature dictionaries ready for DynamoDB.
    """
    # If multiple records per user, keep the most recent
    df = df.sort_values("timestamp").groupby("user_id").tail(1)
    
    features = []
    for _, row in df.iterrows():
        # Compute derived feature
        avg_clicks_per_page = row["num_clicks"] / row["page_views"]
        
        feature_record = {
            "user_id": str(row["user_id"]),
            "date": date_str,
            "page_views": int(row["page_views"]),
            "session_duration_sec": int(row["session_duration_sec"]),
            "num_clicks": int(row["num_clicks"]),
            "avg_clicks_per_page": float(avg_clicks_per_page),
            "converted": int(row["converted"])
        }
        features.append(feature_record)
    
    print(f"Computed features for {len(features)} users")
    return features


def write_features_to_dynamodb(features, table_name):
    """
    Write feature records to DynamoDB.
    DynamoDB will overwrite if the same (user_id, date) key already exists,
    making this script safe to re-run for the same date.
    """
    dynamodb = boto3.resource("dynamodb", region_name=AWS_REGION)
    table = dynamodb.Table(table_name)
    
    success_count = 0
    error_count = 0
    
    for feature in features:
        try:
            table.put_item(Item=feature)
            success_count += 1
        except Exception as e:
            print(f"Error writing feature for user {feature['user_id']}: {e}")
            error_count += 1
    
    print(f"Successfully wrote {success_count} records to DynamoDB")
    if error_count > 0:
        print(f"Failed to write {error_count} records")
    
    return success_count, error_count


def main():
    parser = argparse.ArgumentParser(
        description="Run daily ETL to compute features and populate feature store"
    )
    parser.add_argument(
        "--date",
        required=True,
        help="Date to process in YYYY-MM-DD format (e.g., 2025-01-15)"
    )
    parser.add_argument(
        "--bucket",
        default=S3_BUCKET,
        help=f"S3 bucket name (default: {S3_BUCKET})"
    )
    parser.add_argument(
        "--table",
        default=DYNAMODB_TABLE,
        help=f"DynamoDB table name (default: {DYNAMODB_TABLE})"
    )
    
    args = parser.parse_args()
    
    # Validate date format
    if not validate_date(args.date):
        print(f"Error: Invalid date format '{args.date}'. Expected YYYY-MM-DD")
        sys.exit(1)
    
    print(f"Starting ETL for date: {args.date}")
    
    # Step 1: Read raw data from S3
    df = read_raw_data_from_s3(args.bucket, args.date)
    if df is None or df.empty:
        print("No data to process. Exiting.")
        sys.exit(1)
    
    # Step 2: Validate and clean data
    df = validate_raw_data(df)
    if df is None or df.empty:
        print("No valid data after validation. Exiting.")
        sys.exit(1)
    
    # Step 3: Compute features
    features = compute_features(df, args.date)
    if not features:
        print("No features computed. Exiting.")
        sys.exit(1)
    
    # Step 4: Write to DynamoDB
    success_count, error_count = write_features_to_dynamodb(features, args.table)
    
    if error_count > 0:
        print(f"ETL completed with {error_count} errors")
        sys.exit(1)
    
    print(f"ETL completed successfully for {args.date}")


if __name__ == "__main__":
    main()