targetScope = 'subscription'

// Contoso supplier onboarding on Microsoft Foundry. Deployed with `azd up` (see docs/deploy.md).
//
// Security posture by default:
// * No keys or secrets anywhere. Every service has local (key) auth disabled; identities are Microsoft Entra ID.
// * One user-assigned managed identity per workload, with only the roles it needs (modules/roles.bicep).
// * The MCP server is reached through API Management, which validates an Entra token, applies rate limits and calls
//   the server with its own identity. Container Apps authentication rejects anything else.
// * Diagnostics from every service go to one Log Analytics workspace.
// Public endpoints are used, protected by Entra auth. Private networking is the next hardening step (docs/security.md).

@minLength(1)
@maxLength(40)
@description('azd environment name, used in resource names.')
param environmentName string

@description('Region for all resources. Pick one where your chosen model is available in Foundry.')
param location string

@description('Object id of the person or pipeline running the deployment, granted rights to provision agents and index policies.')
param principalId string = ''

@allowed(['User', 'ServicePrincipal'])
param principalType string = 'User'

@description('Model to deploy for the agents. Check regional availability and your quota first.')
param modelName string = 'gpt-4.1'
param modelVersion string = '2025-04-14'
param modelCapacity int = 30

@description('Application (client) id of the Entra app registration that represents the MCP API. Required for a working deployment: API Management validates tokens for this audience and Container Apps authentication uses it.')
param mcpAppClientId string = ''

@description('Container image for the MCP server. azd replaces this on deploy.')
param mcpImage string = ''

@description('Deploy the orchestrator worker as a scheduled Container Apps job.')
param deployOrchestrator bool = false
param orchestratorImage string = ''

@description('Publisher email for API Management.')
param apimPublisherEmail string = 'procurement-platform@contoso.com'

var tags = { 'azd-env-name': environmentName, solution: 'contoso-supplier-onboarding' }
var token = toLower(uniqueString(subscription().id, environmentName, location))

resource rg 'Microsoft.Resources/resourceGroups@2024-03-01' = {
  name: 'rg-${environmentName}'
  location: location
  tags: tags
}

module identities 'modules/identities.bicep' = {
  name: 'identities'
  scope: rg
  params: { location: location, tags: tags, token: token }
}

module monitoring 'modules/monitoring.bicep' = {
  name: 'monitoring'
  scope: rg
  params: { location: location, tags: tags, token: token }
}

module foundry 'modules/foundry.bicep' = {
  name: 'foundry'
  scope: rg
  params: {
    location: location
    tags: tags
    token: token
    modelName: modelName
    modelVersion: modelVersion
    modelCapacity: modelCapacity
    searchServiceName: search.outputs.name
    logAnalyticsId: monitoring.outputs.logAnalyticsId
  }
}

module search 'modules/search.bicep' = {
  name: 'search'
  scope: rg
  params: { location: location, tags: tags, token: token, logAnalyticsId: monitoring.outputs.logAnalyticsId }
}

module cosmos 'modules/cosmos.bicep' = {
  name: 'cosmos'
  scope: rg
  params: { location: location, tags: tags, token: token, logAnalyticsId: monitoring.outputs.logAnalyticsId }
}

module apps 'modules/containerapps.bicep' = {
  name: 'containerapps'
  scope: rg
  params: {
    location: location
    tags: tags
    token: token
    logAnalyticsName: monitoring.outputs.logAnalyticsName
    appInsightsConnectionString: monitoring.outputs.appInsightsConnectionString
    mcpIdentityId: identities.outputs.mcpId
    mcpImage: mcpImage
    mcpAppClientId: mcpAppClientId
    apimIdentityClientId: identities.outputs.apimClientId
    deployOrchestrator: deployOrchestrator
    orchestratorImage: orchestratorImage
    orchestratorIdentityId: identities.outputs.orchestratorId
    orchestratorIdentityClientId: identities.outputs.orchestratorClientId
    foundryProjectEndpoint: foundry.outputs.projectEndpoint
    cosmosEndpoint: cosmos.outputs.endpoint
  }
}

module apim 'modules/apim.bicep' = {
  name: 'apim'
  scope: rg
  params: {
    location: location
    tags: tags
    token: token
    publisherEmail: apimPublisherEmail
    apimIdentityId: identities.outputs.apimId
    apimIdentityClientId: identities.outputs.apimClientId
    mcpBackendUrl: 'https://${apps.outputs.mcpFqdn}'
    mcpAppClientId: mcpAppClientId
    logAnalyticsId: monitoring.outputs.logAnalyticsId
  }
}

module roles 'modules/roles.bicep' = {
  name: 'roles'
  scope: rg
  params: {
    foundryAccountName: foundry.outputs.accountName
    foundryProjectName: foundry.outputs.projectName
    foundryProjectPrincipalId: foundry.outputs.projectPrincipalId
    searchServiceName: search.outputs.name
    cosmosAccountName: cosmos.outputs.name
    registryName: apps.outputs.registryName
    orchestratorPrincipalId: identities.outputs.orchestratorPrincipalId
    mcpPrincipalId: identities.outputs.mcpPrincipalId
    principalId: principalId
    principalType: principalType
  }
}

// azd writes these into the environment; the Python code reads them.
output AZURE_RESOURCE_GROUP string = rg.name
output AZURE_CONTAINER_REGISTRY_ENDPOINT string = apps.outputs.registryLoginServer
output FOUNDRY_PROJECT_ENDPOINT string = foundry.outputs.projectEndpoint
output FOUNDRY_MODEL_DEPLOYMENT string = foundry.outputs.modelDeploymentName
output SEARCH_ENDPOINT string = search.outputs.endpoint
output SEARCH_CONNECTION_ID string = foundry.outputs.searchConnectionId
output COSMOS_ENDPOINT string = cosmos.outputs.endpoint
output MCP_SERVER_URL string = '${apim.outputs.gatewayUrl}/supplier-data/mcp'
output APPLICATIONINSIGHTS_CONNECTION_STRING string = monitoring.outputs.appInsightsConnectionString
output MCP_DIRECT_ACCESS_WARNING string = empty(mcpAppClientId) ? 'mcpAppClientId was not set: API Management rejects every MCP call and the MCP app has no platform authentication. Create the app registration in docs/deploy.md and run azd provision again.' : ''
