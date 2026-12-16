param location string
param tags object
param token string

// One identity per workload, so each gets only the roles it needs and can be revoked on its own.
resource orchestrator 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'id-orchestrator-${token}'
  location: location
  tags: tags
}

resource mcp 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'id-mcp-${token}'
  location: location
  tags: tags
}

resource apim 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'id-apim-${token}'
  location: location
  tags: tags
}

output orchestratorId string = orchestrator.id
output orchestratorPrincipalId string = orchestrator.properties.principalId
output orchestratorClientId string = orchestrator.properties.clientId
output mcpId string = mcp.id
output mcpPrincipalId string = mcp.properties.principalId
output apimId string = apim.id
output apimClientId string = apim.properties.clientId
