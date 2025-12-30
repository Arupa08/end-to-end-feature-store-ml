output "api_endpoint" {
  description = "HTTP API endpoint for inference"
  value       = "${aws_apigatewayv2_api.inference_api.api_endpoint}/predict"
}

output "s3_bucket_name" {
  description = "Name of the S3 bucket for raw data"
  value       = aws_s3_bucket.ml_pipeline.id
}

output "dynamodb_table_name" {
  description = "Name of the DynamoDB feature store table"
  value       = aws_dynamodb_table.feature_store.name
}

output "lambda_function_name" {
  description = "Name of the Lambda inference function"
  value       = aws_lambda_function.inference.function_name
}