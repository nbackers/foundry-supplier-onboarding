// Least-privilege role assignments. Built-in role definition ids are global constants; confirm them in your cloud with
// `az role definition list --name "<role name>" --query "[].name"` before relying on this in a regulated environment.
param foundryAccountName string
param foundryProjectName string
param foundryProjectPrincipalId string
param searchServiceName string
param cosmosAccountName string
param registryName string
param orchestratorPrincipalId string
param mcpPrincipalId string
param principalId string
param principalType string

var role = {
  azureAiUser: '53ca6127-db72-4b80-b1b0-d0d14a2a4dc8' // Azure AI User: invoke agents in a Foundry project
  searchIndexDataReader: '1407120a-92aa-4202-b7e9-c0e197c71c8f' // Search Index Data Reader
  searchIndexDataContributor: '8ebe5a00-799e-43f5-93ac-243d3dce84a7' // Search Index Data Contributor
  searchServiceContributor: '7ca78c08-252a-4471-8644-bb5ff32d4ba0' // Search Service Contributor
  acrPull: '7f951dab-8ed8-4a5d-af24-f8a0b8e3d3c6' // AcrPull
}
var cosmosDataContributor = '00000000-0000-0000-0000-000000000002' // Cosmos DB Built-in Data Contributor (data plane)

resource account 'Microsoft.CognitiveServices/accounts@2025-06-01' existing = {
  name: foundryAccountName
}
resource project 'Microsoft.CognitiveServices/accounts/projects@2025-06-01' existing = {
  parent: account
  name: foundryProjectName
}
resource search 'Microsoft.Search/searchServices@2023-11-01' existing = {
  name: searchServiceName
}
resource cosmos 'Microsoft.DocumentDB/databaseAccounts@2024-11-15' existing = {
  name: cosmosAccountName
}
resource registry 'Microsoft.ContainerRegistry/registries@2023-07-01' existing = {
  name: registryName
}

// Orchestrator: invoke agents, read and write cases, pull its image. Nothing else.
resource orchestratorAi 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(project.id, orchestratorPrincipalId, role.azureAiUser)
  scope: project
  properties: { principalId: orchestratorPrincipalId, principalType: 'ServicePrincipal', roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', role.azureAiUser) }
}
resource orchestratorCosmos 'Microsoft.DocumentDB/databaseAccounts/sqlRoleAssignments@2024-11-15' = {
  parent: cosmos
  name: guid(cosmos.id, orchestratorPrincipalId, cosmosDataContributor)
  properties: { principalId: orchestratorPrincipalId, roleDefinitionId: '${cosmos.id}/sqlRoleDefinitions/${cosmosDataContributor}', scope: '${cosmos.id}/dbs/onboarding' }
}
resource orchestratorPull 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(registry.id, orchestratorPrincipalId, role.acrPull)
  scope: registry
  properties: { principalId: orchestratorPrincipalId, principalType: 'ServicePrincipal', roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', role.acrPull) }
}

// MCP server: pull its image. It reads only the data baked into the image.
resource mcpPull 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(registry.id, mcpPrincipalId, role.acrPull)
  scope: registry
  properties: { principalId: mcpPrincipalId, principalType: 'ServicePrincipal', roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', role.acrPull) }
}

// Foundry project: read the policy index for the Risk analyst's search tool. Read only.
resource projectSearch 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(search.id, foundryProjectPrincipalId, role.searchIndexDataReader)
  scope: search
  properties: { principalId: foundryProjectPrincipalId, principalType: 'ServicePrincipal', roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', role.searchIndexDataReader) }
}

// Deployer: create agent versions, build the policy index, run the live evaluation.
resource deployerAi 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (!empty(principalId)) {
  name: guid(project.id, principalId, role.azureAiUser)
  scope: project
  properties: { principalId: principalId, principalType: principalType, roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', role.azureAiUser) }
}
resource deployerIndex 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (!empty(principalId)) {
  name: guid(search.id, principalId, role.searchIndexDataContributor)
  scope: search
  properties: { principalId: principalId, principalType: principalType, roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', role.searchIndexDataContributor) }
}
resource deployerSearch 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (!empty(principalId)) {
  name: guid(search.id, principalId, role.searchServiceContributor)
  scope: search
  properties: { principalId: principalId, principalType: principalType, roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', role.searchServiceContributor) }
}
