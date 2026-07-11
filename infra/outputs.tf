output "raw_bucket_name" {
  description = "S3 bucket used by S3_BUCKET in production."
  value       = aws_s3_bucket.raw.bucket
}

