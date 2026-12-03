resource "aws_cloudwatch_log_group" "cognito_token_generation" {
  name              = "/aws/lambda/${local.app_name}-cognito-token"
  retention_in_days = var.log_retention_days
}

resource "aws_iam_role" "cognito_token_generation" {
  name = "${local.app_name}-cognito-token"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "lambda.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy" "cognito_token_generation_logs" {
  name = "logs"
  role = aws_iam_role.cognito_token_generation.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
      Resource = "${aws_cloudwatch_log_group.cognito_token_generation.arn}:*"
    }]
  })
}

resource "aws_lambda_function" "cognito_token_generation" {
  function_name = "${local.app_name}-cognito-token"
  role          = aws_iam_role.cognito_token_generation.arn
  runtime       = "python3.15"
  handler       = "app.cognito_token_generation.handler"

  s3_bucket        = var.artifacts_bucket
  s3_key           = "${var.app_name}/api-${var.lambda_hash}.zip"
  source_code_hash = base64encode(var.lambda_hash)
  timeout          = 3

  environment {
    variables = {
      COGNITO_RESOURCE_AUDIENCE = local.resource_audience
    }
  }

  depends_on = [aws_iam_role_policy.cognito_token_generation_logs]
}

resource "aws_lambda_permission" "cognito_pre_token_generation" {
  statement_id   = "AllowBlogPoolTokenGeneration"
  action         = "lambda:InvokeFunction"
  function_name  = aws_lambda_function.cognito_token_generation.function_name
  principal      = "cognito-idp.amazonaws.com"
  source_arn     = aws_cognito_user_pool.blog.arn
  source_account = data.aws_caller_identity.current.account_id
}
