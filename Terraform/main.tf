terraform {
  required_version = ">= 1.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

provider "aws" {
  region = var.aws_region
}

# S3 bucket for raw data ingestion by ETL jobs
# Not accessed by the Lambda inference function
resource "aws_s3_bucket" "ml_pipeline" {
  bucket = var.s3_bucket_name

  tags = {
    Name        = "ML Pipeline Data"
    Environment = "dev"
  }
}

# Block public access to S3 bucket
resource "aws_s3_bucket_public_access_block" "ml_pipeline" {
  bucket = aws_s3_bucket.ml_pipeline.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# DynamoDB table for feature store
resource "aws_dynamodb_table" "feature_store" {
  name           = var.dynamodb_table_name
  billing_mode   = "PAY_PER_REQUEST"  # No need to provision capacity for this task
  hash_key       = "user_id"
  range_key      = "date"

  attribute {
    name = "user_id"
    type = "S"
  }

  attribute {
    name = "date"
    type = "S"
  }

  tags = {
    Name        = "Feature Store"
    Environment = "dev"
  }
}

# IAM role for Lambda execution
resource "aws_iam_role" "lambda_role" {
  name = "ml_inference_lambda_role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Action = "sts:AssumeRole"
        Effect = "Allow"
        Principal = {
          Service = "lambda.amazonaws.com"
        }
      }
    ]
  })

  tags = {
    Name = "Lambda Execution Role"
  }
}

# IAM policy for Lambda to access DynamoDB
resource "aws_iam_role_policy" "lambda_dynamodb_policy" {
  name = "lambda_dynamodb_access"
  role = aws_iam_role.lambda_role.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "dynamodb:GetItem"
        ]
        Resource = aws_dynamodb_table.feature_store.arn
      }
    ]
  })
}

# Attach basic Lambda execution policy for CloudWatch Logs
resource "aws_iam_role_policy_attachment" "lambda_basic_execution" {
  role       = aws_iam_role.lambda_role.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

# Lambda function for inference
# Assumes lambda_function.zip is a pre-built deployment package
# containing lambda_handler.py and model.pkl
resource "aws_lambda_function" "inference" {
  filename         = "lambda_function.zip"
  function_name    = "ml_inference"
  role            = aws_iam_role.lambda_role.arn
  handler         = "lambda_handler.lambda_handler"
  runtime         = "python3.11"
  timeout         = 30
  memory_size     = 512

  environment {
    variables = {
      DYNAMODB_TABLE = aws_dynamodb_table.feature_store.name
      AWS_REGION     = var.aws_region
    }
  }

  tags = {
    Name = "ML Inference Function"
  }
}

# API Gateway REST API
resource "aws_apigatewayv2_api" "inference_api" {
  name          = "ml-inference-api"
  protocol_type = "HTTP"
  description   = "HTTP API for ML inference endpoint"

  tags = {
    Name = "ML Inference API"
  }
}

# API Gateway integration with Lambda
resource "aws_apigatewayv2_integration" "lambda_integration" {
  api_id                 = aws_apigatewayv2_api.inference_api.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.inference.invoke_arn
  payload_format_version = "2.0"
}

# API Gateway route for POST /predict
resource "aws_apigatewayv2_route" "predict_route" {
  api_id    = aws_apigatewayv2_api.inference_api.id
  route_key = "POST /predict"
  target    = "integrations/${aws_apigatewayv2_integration.lambda_integration.id}"
}

# API Gateway stage (default deployment)
resource "aws_apigatewayv2_stage" "default_stage" {
  api_id      = aws_apigatewayv2_api.inference_api.id
  name        = "$default"
  auto_deploy = true

  tags = {
    Name = "Default Stage"
  }
}

# Permission for API Gateway to invoke Lambda
resource "aws_lambda_permission" "api_gateway_invoke" {
  statement_id  = "AllowAPIGatewayInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.inference.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.inference_api.execution_arn}/*/*"
}