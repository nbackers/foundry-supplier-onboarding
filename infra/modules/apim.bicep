param location string
param tags object
param token string
param publisherEmail string
param apimIdentityId string
param apimIdentityClientId string
param mcpBackendUrl string
param mcpAppClientId string
param logAnalyticsId string

@description('Audience the caller (the Foundry project connection) must request a token for. Defaults to the MCP app registration.')
param callerAudience string = empty(mcpAppClientId) ? '' : 'api://${mcpAppClientId}'

resource apim 'Microsoft.ApiManagement/service@2024-05-01' = {
  name: 'apim-${token}'
  location: location
  tags: tags
  sku: { name: 'BasicV2', capacity: 1 }
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${apimIdentityId}': {} } }
  properties: {
    publisherEmail: publisherEmail
    publisherName: 'Contoso Procurement Platform'
  }
}

resource api 'Microsoft.ApiManagement/service/apis@2024-05-01' = {
  parent: apim
  name: 'supplier-data-mcp'
  properties: {
    displayName: 'Contoso supplier data (MCP)'
    path: 'supplier-data'
    protocols: ['https']
    serviceUrl: mcpBackendUrl
    subscriptionRequired: false // callers authenticate with Entra tokens, not keys
  }
}

resource post 'Microsoft.ApiManagement/service/apis/operations@2024-05-01' = {
  parent: api
  name: 'mcp-post'
  properties: { displayName: 'MCP (streamable HTTP)', method: 'POST', urlTemplate: '/mcp' }
}

var policy = replace(replace(replace(loadTextContent('../policies/mcp-api.xml'), '{{tenant-id}}', tenant().tenantId), '{{caller-audience}}', callerAudience), '{{backend-audience}}', empty(mcpAppClientId) ? environment().resourceManager : 'api://${mcpAppClientId}')

resource apiPolicy 'Microsoft.ApiManagement/service/apis/policies@2024-05-01' = {
  parent: api
  name: 'policy'
  properties: {
    format: 'rawxml'
    value: replace(policy, '{{apim-identity-client-id}}', apimIdentityClientId)
  }
}

resource diagnostics 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'to-log-analytics'
  scope: apim
  properties: {
    workspaceId: logAnalyticsId
    logs: [{ categoryGroup: 'allLogs', enabled: true }]
  }
}

output gatewayUrl string = apim.properties.gatewayUrl
