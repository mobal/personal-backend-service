variable "admin_redirects" {
  description = "Exact HTTPS callback and signed-out URLs of this environment's static admin client."
  type = object({
    callback = string
    logout   = string
  })
  default = null
  validation {
    condition = var.admin_redirects == null ? true : alltrue([
      for url in values(var.admin_redirects) : can(regex("^https://[a-zA-Z0-9.-]+(:[0-9]+)?(/[^*#[:space:]]*)?$", url))
    ])
    error_message = "Supply absolute HTTPS URLs without wildcards or fragments."
  }
}

resource "aws_cognito_user_pool" "blog" {
  name                     = local.app_name
  user_pool_tier           = "ESSENTIALS"
  username_attributes      = ["email"]
  auto_verified_attributes = ["email"]
  mfa_configuration        = "ON"
  deletion_protection      = local.is_production ? "ACTIVE" : "INACTIVE"
  tags                     = merge(var.tags, { Environment = var.stage })

  admin_create_user_config {
    allow_admin_create_user_only = true
  }
  software_token_mfa_configuration {
    enabled = true
  }
  password_policy {
    minimum_length                   = 14
    require_lowercase                = true
    require_uppercase                = true
    require_numbers                  = true
    require_symbols                  = true
    temporary_password_validity_days = 7
  }
  account_recovery_setting {
    recovery_mechanism {
      name     = "verified_email"
      priority = 1
    }
  }
}

resource "aws_cognito_user_pool_domain" "blog" {
  domain                = "${local.app_name}-${data.aws_caller_identity.current.account_id}"
  managed_login_version = 2
  user_pool_id          = aws_cognito_user_pool.blog.id
}

# Authorization is group based: access tokens carry membership in cognito:groups.
resource "aws_cognito_user_group" "post_entitlement" {
  for_each = toset(["posts-read", "posts-write"])

  name         = each.value
  user_pool_id = aws_cognito_user_pool.blog.id
}

resource "aws_cognito_user_pool_client" "admin" {
  name                                 = "${local.app_name}-admin"
  user_pool_id                         = aws_cognito_user_pool.blog.id
  generate_secret                      = false
  allowed_oauth_flows_user_pool_client = var.admin_redirects != null
  allowed_oauth_flows                  = var.admin_redirects == null ? null : ["code"]
  allowed_oauth_scopes                 = var.admin_redirects == null ? null : ["openid", "email", "profile"]
  supported_identity_providers         = ["COGNITO"]
  explicit_auth_flows                  = []
  callback_urls                        = var.admin_redirects == null ? null : [var.admin_redirects.callback]
  logout_urls                          = var.admin_redirects == null ? null : [var.admin_redirects.logout]
  prevent_user_existence_errors        = "ENABLED"
  enable_token_revocation              = true
  access_token_validity                = 15
  id_token_validity                    = 15
  refresh_token_validity               = 1
  token_validity_units {
    access_token  = "minutes"
    id_token      = "minutes"
    refresh_token = "days"
  }
  refresh_token_rotation {
    feature                    = "ENABLED"
    retry_grace_period_seconds = 5
  }
}

resource "aws_cognito_managed_login_branding" "admin" {
  count                       = var.admin_redirects == null ? 0 : 1
  user_pool_id                = aws_cognito_user_pool.blog.id
  client_id                   = aws_cognito_user_pool_client.admin.id
  use_cognito_provided_values = true
  depends_on                  = [aws_cognito_user_pool_domain.blog]
}

locals {
  cognito_issuer = "https://${aws_cognito_user_pool.blog.endpoint}"
}

output "cognito" {
  value = {
    user_pool_id  = aws_cognito_user_pool.blog.id
    issuer        = local.cognito_issuer
    jwks_url      = "${local.cognito_issuer}/.well-known/jwks.json"
    discovery_url = "${local.cognito_issuer}/.well-known/openid-configuration"
    login_domain  = "https://${aws_cognito_user_pool_domain.blog.domain}.auth.${var.aws_region}.amazoncognito.com"
    client_id     = aws_cognito_user_pool_client.admin.id
    scopes        = aws_cognito_user_pool_client.admin.allowed_oauth_scopes
    groups        = sort([for group in aws_cognito_user_group.post_entitlement : group.name])
  }
}

moved {
  from = aws_cognito_managed_login_branding.admin
  to   = aws_cognito_managed_login_branding.admin[0]
}
