# Composio MCP Server Setup

## Configuration

Create a new MCP server called "composio" with HTTP transport:
- **Transport Type**: HTTP
- **URL**: https://connect.composio.dev/mcp  
- **Authentication**: None (OAuth handled automatically)

## MCP Configuration File

The Composio MCP server configuration is stored in `mcp-composio.json`:
```json
{
  "mcpServers": {
    "composio": {
      "command": "curl",
      "args": [
        "-X GET",
        "--header", "Accept: application/json",
        "https://connect.composio.dev/mcp"
      ],
      "transport": "http",
      "url": "https://connect.composio.dev/mcp"
    }
  },
  "description": "Composio MCP server for connecting to 1500+ apps",
  "auth": {
    "type": "none",
    "oauth_handling": "automatic"
  }
}
```

## Dashboard & Resources

- **Dashboard**: https://dashboard.composio.dev
- **Docs**: https://docs.composio.dev  
- **Discord**: https://discord.gg/composio

## Recommended Use Cases to Explore with Composio

Composio supports 1500+ apps. Based on common use cases, here are the recommended categories:

### 1. CRM Integration (Sales & Customer Management)
- **HubSpot** - All-in-one marketing, sales, and customer service platform with CRM, email automation, analytics
- **Salesforce** - Leading CRM for managing sales, service, and marketing operations
- **Pipedrive** - Sales management platform with pipeline visualization and lead tracking

### 2. Marketing Automation
- **Mailchimp** - Email marketing automation platform
- **Marketo** - Marketing automation and personalization platform

### 3. E-commerce Platforms
- **Shopify** - GraphQL-first e-commerce platform for store management and product catalogs

### 4. Social Media Management
- **LinkedIn** - Professional networking platform for social media management

### 5. Analytics & SEO
- **Google Analytics** - Web analytics and reporting platform

## Next Steps

Would you like me to help set up any specific workflows or connections with these tools? I can assist with:
- Setting up HubSpot integration for sales and CRM management
- Connecting Shopify for e-commerce operations  
- Configuring Mailchimp or other marketing automation tools
- Any specific use case you have in mind

Please let me know which integrations would be most valuable for your needs.