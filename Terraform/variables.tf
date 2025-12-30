variable "aws_region" {
  description = "AWS region for all resources"
  type        = string
  default     = "us-east-1"
}

variable "s3_bucket_name" {
  description = "Name of S3 bucket for raw data and models"
  type        = string
  default     = "ml-pipeline-bucket"
}

variable "dynamodb_table_name" {
  description = "Name of DynamoDB table for feature store"
  type        = string
  default     = "user_features"
}