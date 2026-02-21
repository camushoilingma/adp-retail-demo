variable "secret_id" {
  description = "Tencent Cloud API SecretId"
  type        = string
  sensitive   = true
}

variable "secret_key" {
  description = "Tencent Cloud API SecretKey"
  type        = string
  sensitive   = true
}

variable "region" {
  description = "Tencent Cloud region for the Lighthouse instance"
  type        = string
  default     = "ap-singapore"
}

variable "zone" {
  description = "Availability zone within the region"
  type        = string
  default     = "ap-singapore-3"
}

variable "instance_name" {
  description = "Name for the Lighthouse instance"
  type        = string
  default     = "tcshop-chatbot"
}

variable "bundle_id" {
  description = "Lighthouse bundle (plan) ID — determines CPU/RAM/disk/bandwidth. Run `terraform apply -target=data.tencentcloud_lighthouse_instance_bundle.available` to list options."
  type        = string
  default     = "bundle_gen_mc_med2_01"
}

variable "blueprint_id" {
  description = "Lighthouse blueprint (image) ID. Use data source output to pick one."
  type        = string
  default     = ""
}

variable "period" {
  description = "Subscription length in months (1, 2, 3, 6, 12, 24, 36, 48)"
  type        = number
  default     = 1
}

variable "renew_flag" {
  description = "Auto-renewal flag: NOTIFY_AND_AUTO_RENEW, NOTIFY_AND_MANUAL_RENEW, DISABLE_NOTIFY_AND_MANUAL_RENEW"
  type        = string
  default     = "NOTIFY_AND_MANUAL_RENEW"
}

# ── App-level env vars baked into cloud-init ──

variable "app_tencent_secret_id" {
  description = "TENCENT_SECRET_ID for the chatbot .env file"
  type        = string
  sensitive   = true
}

variable "app_tencent_secret_key" {
  description = "TENCENT_SECRET_KEY for the chatbot .env file"
  type        = string
  sensitive   = true
}

variable "app_adp_bot_biz_id" {
  description = "ADP_BOT_BIZ_ID for the chatbot"
  type        = string
  default     = ""
}

variable "app_adp_app_key" {
  description = "ADP_APP_KEY for the chatbot"
  type        = string
  default     = ""
}

variable "app_adp_region" {
  description = "ADP_REGION used by the chatbot"
  type        = string
  default     = "ap-jakarta"
}

# ── MCP BigQuery (deployed on same Lighthouse) ──

variable "bq_project" {
  description = "GCP project ID for MCP BigQuery server"
  type        = string
  default     = "e-commerce-488012"
}

variable "bq_datasets" {
  description = "Comma-separated BigQuery dataset IDs for MCP BigQuery server"
  type        = string
  default     = "olist_data"
}

variable "bq_location" {
  description = "BigQuery dataset location (e.g. US, europe-west1)"
  type        = string
  default     = "US"
}
