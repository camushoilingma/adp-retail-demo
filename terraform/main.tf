terraform {
  required_version = ">= 1.3"

  required_providers {
    tencentcloud = {
      source  = "tencentcloudstack/tencentcloud"
      version = ">= 1.81.0"
    }
  }
}

provider "tencentcloud" {
  secret_id  = var.secret_id
  secret_key = var.secret_key
  region     = var.region
}

# ─── Data: discover available blueprints & bundles ───────────────

data "tencentcloud_lighthouse_bundle" "available" {}

data "tencentcloud_lighthouse_instance_blueprint" "ubuntu" {}

# Pick the first Ubuntu 22.04 blueprint, or use the user-supplied ID.
locals {
  ubuntu_blueprints = [
    for bp in data.tencentcloud_lighthouse_instance_blueprint.ubuntu.blueprint_set :
    bp if can(regex("Ubuntu.*22", bp.display_title))
  ]
  chosen_blueprint_id = (
    var.blueprint_id != ""
    ? var.blueprint_id
    : try(local.ubuntu_blueprints[0].blueprint_id, "")
  )
}

# ─── Lighthouse Instance ────────────────────────────────────────

resource "tencentcloud_lighthouse_instance" "chatbot" {
  instance_name = var.instance_name
  bundle_id     = var.bundle_id
  blueprint_id  = local.chosen_blueprint_id
  zone          = var.zone
  period        = var.period
  renew_flag    = var.renew_flag
}

# ─── Firewall Rules ─────────────────────────────────────────────

resource "tencentcloud_lighthouse_firewall_rule" "chatbot" {
  instance_id = tencentcloud_lighthouse_instance.chatbot.id

  firewall_rules {
    protocol                  = "TCP"
    port                      = "22"
    cidr_block                = "0.0.0.0/0"
    action                    = "ACCEPT"
    firewall_rule_description = "SSH"
  }

  firewall_rules {
    protocol                  = "TCP"
    port                      = "80"
    cidr_block                = "0.0.0.0/0"
    action                    = "ACCEPT"
    firewall_rule_description = "HTTP"
  }

  firewall_rules {
    protocol                  = "TCP"
    port                      = "443"
    cidr_block                = "0.0.0.0/0"
    action                    = "ACCEPT"
    firewall_rule_description = "HTTPS"
  }

  firewall_rules {
    protocol                  = "TCP"
    port                      = "5000"
    cidr_block                = "0.0.0.0/0"
    action                    = "ACCEPT"
    firewall_rule_description = "Flask dev server"
  }

  firewall_rules {
    protocol                  = "TCP"
    port                      = "8080"
    cidr_block                = "0.0.0.0/0"
    action                    = "ACCEPT"
    firewall_rule_description = "MCP BigQuery SSE"
  }
}
