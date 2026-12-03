resource "aws_lambda_function" "fastapi" {
  function_name = "${local.app_name}-fastapi"
  role          = aws_iam_role.lambda_role.arn
  runtime       = "python3.15"
  handler       = "app.api_handler.handler"

  s3_bucket = var.artifacts_bucket
  s3_key    = "${var.app_name}/api-${var.lambda_hash}.zip"

  source_code_hash = base64encode(var.lambda_hash)

  timeout     = var.timeout
  memory_size = var.memory_size

  layers = [
    aws_lambda_layer_version.requirements_lambda_layer.arn
  ]

  environment {
    variables = merge({
      API_GATEWAY_ID              = aws_apigatewayv2_api.http_api.id
      APP_NAME                    = var.app_name
      ATTACHMENTS_BUCKET_NAME     = aws_s3_bucket.attachments.id
      BLOG_DESCRIPTION            = var.blog_description
      BLOG_TITLE                  = var.blog_title
      BLOG_URL                    = var.blog_url
      COGNITO_ISSUER              = local.cognito_issuer
      COGNITO_JWKS_URL            = "${local.cognito_issuer}/.well-known/jwks.json"
      COGNITO_CLIENT_ID           = aws_cognito_user_pool_client.admin.id
      COGNITO_RESOURCE_AUDIENCE   = local.resource_audience
      DEBUG                       = var.debug
      POWERTOOLS_LOG_LEVEL        = var.powertools_log_level
      POWERTOOLS_LOGGER_LOG_EVENT = var.powertools_logger_log_event
      POWERTOOLS_SERVICE_NAME     = var.powertools_service_name
      POWERTOOLS_DEBUG            = var.debug
      STAGE                       = var.stage
      }, var.ssh_host != "" ? {
      SSH_HOST                    = var.ssh_host
      SSH_KNOWN_HOSTS             = var.ssh_known_hosts
      SSH_PASSWORD_SSM_PARAM_NAME = local.ssh_password_parameter_name
      SSH_ROOT_PATH               = var.ssh_root_path
      SSH_USERNAME                = var.ssh_username
    } : {})
  }

  depends_on = [
    aws_iam_role_policy_attachment.lambda_policy_attachment,
    aws_lambda_layer_version.requirements_lambda_layer,
    aws_cloudwatch_log_group.lambda,
  ]
}
