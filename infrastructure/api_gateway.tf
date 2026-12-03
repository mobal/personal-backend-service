resource "aws_apigatewayv2_api" "http_api" {
  name          = "${local.app_name}-fastapi"
  protocol_type = "HTTP"
}

resource "aws_apigatewayv2_integration" "lambda" {
  api_id                 = aws_apigatewayv2_api.http_api.id
  integration_method     = "POST"
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.fastapi.arn
  payload_format_version = "2.0"
}

resource "aws_apigatewayv2_route" "any" {
  api_id    = aws_apigatewayv2_api.http_api.id
  route_key = "$default"
  target    = "integrations/${aws_apigatewayv2_integration.lambda.id}"
}

resource "aws_apigatewayv2_stage" "default" {
  api_id      = aws_apigatewayv2_api.http_api.id
  name        = "$default"
  auto_deploy = true

  default_route_settings {
    throttling_burst_limit = var.throttling_burst_limit
    throttling_rate_limit  = var.throttling_rate_limit
  }
}

resource "aws_lambda_permission" "apigw" {
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.fastapi.arn
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.http_api.execution_arn}/*/*"
  statement_id  = "AllowExecutionFromAPIGateway"
}

# Cognito access tokens carry no aud unless a resource binding is requested, so
# API Gateway matches the configured audience against client_id. Group
# membership (posts-write) is enforced in the application.
resource "aws_apigatewayv2_authorizer" "blog_writer" {
  api_id           = aws_apigatewayv2_api.http_api.id
  authorizer_type  = "JWT"
  name             = "cognito-blog-writer"
  identity_sources = ["$request.header.Authorization"]

  jwt_configuration {
    issuer   = local.cognito_issuer
    audience = [aws_cognito_user_pool_client.admin.id]
  }
}

resource "aws_apigatewayv2_route" "write" {
  for_each = toset([
    "POST /api/v1/posts",
    "PUT /api/v1/posts/{uuid}",
    "DELETE /api/v1/posts/{uuid}",
    "POST /api/v1/posts/{uuid}/publish",
    "POST /api/v1/posts/{post_uuid}/attachments",
  ])

  api_id             = aws_apigatewayv2_api.http_api.id
  route_key          = each.value
  target             = "integrations/${aws_apigatewayv2_integration.lambda.id}"
  authorization_type = "JWT"
  authorizer_id      = aws_apigatewayv2_authorizer.blog_writer.id
}
