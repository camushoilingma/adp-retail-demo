output "instance_id" {
  description = "Lighthouse instance ID"
  value       = tencentcloud_lighthouse_instance.chatbot.id
}

output "public_ip" {
  description = "Public IP address of the Lighthouse instance"
  value       = tencentcloud_lighthouse_instance.chatbot.public_addresses
}

output "private_ip" {
  description = "Private IP address"
  value       = tencentcloud_lighthouse_instance.chatbot.private_addresses
}

output "ssh_command" {
  description = "SSH command to connect"
  value       = "ssh ubuntu@${try(tencentcloud_lighthouse_instance.chatbot.public_addresses[0], "PENDING")}"
}

output "mcp_bigquery_url" {
  description = "MCP BigQuery SSE base URL (if deployed)"
  value       = "http://${try(tencentcloud_lighthouse_instance.chatbot.public_addresses[0], "PENDING")}:8080"
}

output "available_bundles" {
  description = "Available Lighthouse bundles in the region (for choosing bundle_id)"
  value = [
    for b in data.tencentcloud_lighthouse_bundle.available.bundle_set : {
      bundle_id      = b.bundle_id
      display_price  = b.price.instance_price.original_bundle_price
      cpu            = b.cpu
      memory         = b.memory
      system_disk_gb = b.system_disk_size
      bandwidth_mbps = b.internet_max_bandwidth_out
    }
  ]
}

output "available_ubuntu_blueprints" {
  description = "Available Ubuntu blueprints (for choosing blueprint_id)"
  value = [
    for bp in local.ubuntu_blueprints : {
      blueprint_id = bp.blueprint_id
      title        = bp.display_title
    }
  ]
}
