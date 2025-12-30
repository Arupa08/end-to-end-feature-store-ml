# End-to-End ML Pipeline: Feature Store and Inference

## Overview

This project demonstrates a simple, end-to-end machine learning pipeline that computes features from raw data, stores them in a feature store, trains a classification model, and serves predictions through a serverless inference endpoint.

**Problem:** Predict whether a user will convert (binary classification) based on behavioral features like page views, session duration, and click activity.

---

## Pipeline Flow
```
1. Raw CSV data arrives daily in S3
2. ETL script computes features and writes to DynamoDB
3. Training script reads features from DynamoDB and trains a model
4. Model is packaged with Lambda function for inference
5. API Gateway exposes Lambda as HTTP endpoint
```

**Architecture Diagram:**
```
S3 (raw/YYYY-MM-DD.csv)
    ↓
ETL Script (daily_etl.py)
    ↓
DynamoDB (user_features table)
    ↓
Training Script (train.py) → model.pkl
    ↓
Lambda + API Gateway (inference endpoint)
    ↑
DynamoDB (feature lookup)
```

---

## Design Decisions

### Feature Store: DynamoDB

DynamoDB was chosen for the feature store because:
- Simple key-value access pattern (`user_id`, `date` lookup)
- Serverless with no infrastructure management
- Fast single-item reads for inference
- Natural fit for storing daily feature snapshots

I did not use an existing feature store framework (e.g., Feast) to keep the implementation minimal and focused on demonstrating core concepts.

### ETL: Standalone Python Script

The ETL job is implemented as `daily_etl.py`:
- Reads one day's CSV from S3
- Validates and cleans the data
- Computes derived features (e.g., `avg_clicks_per_page`)
- Writes records to DynamoDB (one per user)

The script is designed to be run once per day via external scheduling (e.g., cron, EventBridge). Re-running for the same date is safe because DynamoDB overwrites records with the same primary key.

### Model: Scikit-learn Logistic Regression

I used Logistic Regression because:
- Simple and interpretable
- Fast to train and serve
- Sufficient to demonstrate the pipeline end-to-end

The model is serialized using `joblib` and saved locally as `model.pkl`. For deployment, the model file is packaged directly with the Lambda function.

### Inference: AWS Lambda + API Gateway

Lambda provides a serverless inference endpoint:
- No server management required
- Triggered via HTTP POST through API Gateway
- Loads the model at cold start and caches it in memory
- Fetches features from DynamoDB using `get_item`

---

## Project Structure
```
ml-pipeline/
├── etl/
│   └── daily_etl.py           # Computes features from raw CSV, writes to DynamoDB
├── training/
│   └── train.py               # Trains model from feature store
├── inference/
│   └── lambda_handler.py      # Lambda function for predictions
├── terraform/
│   ├── main.tf                # Infrastructure definition
│   ├── variables.tf           # Configuration variables
│   └── outputs.tf             # Exported values (API endpoint, etc.)
└── README.md
```

---

## Data Schema

### Raw Data (S3)

Daily CSV files stored at `s3://ml-pipeline-bucket/raw/YYYY-MM-DD.csv`:

| Column                | Type   | Description                          |
|-----------------------|--------|--------------------------------------|
| user_id               | string | Unique user identifier               |
| timestamp             | string | ISO 8601 timestamp                   |
| page_views            | int    | Number of pages viewed               |
| session_duration_sec  | int    | Session duration in seconds          |
| num_clicks            | int    | Number of clicks                     |
| converted             | int    | Label: 1 if converted, 0 otherwise   |

### Feature Store (DynamoDB)

**Table:** `user_features`  
**Primary Key:** `user_id` (partition key), `date` (sort key)

| Attribute              | Type   | Description                          |
|------------------------|--------|--------------------------------------|
| user_id                | string | Unique user identifier               |
| date                   | string | Date in YYYY-MM-DD format            |
| page_views             | number | Number of pages viewed               |
| session_duration_sec   | number | Session duration in seconds          |
| num_clicks             | number | Number of clicks                     |
| avg_clicks_per_page    | number | Derived: num_clicks / page_views     |
| converted              | number | Label (used for training only)       |

---

## Infrastructure

Infrastructure is defined using Terraform in three files:

**main.tf** – Provisions:
- S3 bucket for raw data ingestion
- DynamoDB table for feature store
- Lambda function for inference (packaged with `model.pkl`)
- API Gateway HTTP API with `POST /predict` route
- IAM roles with minimal permissions

**variables.tf** – Configurable parameters:
- AWS region (default: `us-east-1`)
- S3 bucket name (default: `ml-pipeline-bucket`)
- DynamoDB table name (default: `user_features`)

**outputs.tf** – Exports useful values:
- API endpoint URL
- S3 bucket name
- DynamoDB table name
- Lambda function name

To review the infrastructure plan:
```bash
cd terraform
terraform init
terraform plan
```

---

## Usage Examples

### Run ETL for a Specific Date
```bash
python etl/daily_etl.py --date 2025-01-15
```

Expected output:
```
Successfully read 150 rows from s3://ml-pipeline-bucket/raw/2025-01-15.csv
Computed features for 150 users
Successfully wrote 150 records to DynamoDB
ETL completed successfully for 2025-01-15
```

### Train Model
```bash
python training/train.py --start-date 2025-01-01 --end-date 2025-01-31
```

Expected output:
```
Training model using data from 2025-01-01 to 2025-01-31
Total days: 31
Retrieved 4650 records
Final training dataset: 4650 rows

Model Performance:
  accuracy: 0.8234
  precision: 0.7891
  recall: 0.8012
  roc_auc: 0.8567

Model saved to model.pkl
Metrics saved to model_metrics.json
```

### Invoke Inference Endpoint

**Request:**
```bash
curl -X POST https://<api-id>.execute-api.us-east-1.amazonaws.com/predict \
  -H "Content-Type: application/json" \
  -d '{
    "user_id": "u001",
    "date": "2025-01-15"
  }'
```

**Response:**
```json
{
  "user_id": "u001",
  "date": "2025-01-15",
  "prediction": 1,
  "probability": 0.8732
}

## Assumptions

1. Raw data arrives in S3 daily with consistent schema
2. Each CSV contains one row per user per day
3. Features are simple aggregations (no time-based windowing)
4. At inference time, features must already exist in DynamoDB for the requested `user_id` and `date`
5. Model is packaged with the Lambda deployment artifact
6. IAM roles and permissions are managed via Terraform
7. The Lambda deployment package (`lambda_function.zip`) is built externally and contains `lambda_handler.py`, `model.pkl`, and dependencies

## Key Takeaways

This project demonstrates:
- A simple but complete ML pipeline from raw data to inference
- Use of DynamoDB as a lightweight feature store
- Clear separation between ETL, training, and inference
- Infrastructure-as-code using Terraform
- Serverless inference with AWS Lambda

The implementation prioritizes clarity and correctness over complexity, suitable for understanding core ML engineering patterns.