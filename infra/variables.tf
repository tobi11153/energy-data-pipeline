variable "aws_region" {
  description = "AWS region for the raw data lake."
  type        = string
  default     = "us-east-1"
}

variable "raw_bucket_name" {
  description = "Globally unique S3 bucket name for immutable EIA payloads."
  type        = string
}

