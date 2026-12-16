param location string
param tags object
@minLength(13)
param token string
param logAnalyticsName string
@secure()
param appInsightsConnectionString string
param mcpIdentityId string
param mcpImage string
param mcpAppClientId string
param apimIdentityClientId string
param deployOrchestrator bool
param orchestratorImage string
param orchestratorIdentityId string
param orchestratorIdentityClientId string
param foundryProjectEndpoint string
param cosmosEndpoint string

var placeholderImage = 'mcr.microsoft.com/k8se/quickstart:latest' // replaced by azd deploy

resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' existing = {
  name: logAnalyticsName
}

resource registry 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  name: 'cr${token}'
  location: location
  tags: tags
  sku: { name: 'Basic' }
  properties: {
    adminUserEnabled: false // pulls use managed identity (AcrPull in roles.bicep)
  }
}

resource env 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: 'cae-${token}'
  location: location
  tags: tags
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logs.properties.customerId
        sharedKey: logs.listKeys().primarySharedKey
      }
    }
  }
}

resource mcp 'Microsoft.App/containerApps@2024-03-01' = {
  name: 'ca-mcp-${token}'
  location: location
  tags: union(tags, { 'azd-service-name': 'mcp' })
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${mcpIdentityId}': {} } }
  properties: {
    managedEnvironmentId: env.id
    configuration: {
      ingress: {
        external: true
        targetPort: 8080
        transport: 'http'
        allowInsecure: false
      }
      registries: [{ server: registry.properties.loginServer, identity: mcpIdentityId }]
    }
    template: {
      containers: [{
        name: 'mcp'
        image: empty(mcpImage) ? placeholderImage : mcpImage
        resources: { cpu: json('0.5'), memory: '1Gi' }
        env: [
          { name: 'MCP_ALLOWED_HOSTS', value: 'ca-mcp-${token}.${env.properties.defaultDomain}' }
        ]
        probes: [{ type: 'Liveness', tcpSocket: { port: 8080 }, periodSeconds: 30 }]
      }]
      scale: { minReplicas: 0, maxReplicas: 3 }
    }
  }
}

// Platform-level token validation: only API Management's identity, presenting a token for the MCP API, gets in.
resource mcpAuth 'Microsoft.App/containerApps/authConfigs@2024-03-01' = if (!empty(mcpAppClientId)) {
  parent: mcp
  name: 'current'
  properties: {
    platform: { enabled: true }
    globalValidation: { unauthenticatedClientAction: 'Return401' }
    identityProviders: {
      azureActiveDirectory: {
        enabled: true
        registration: {
          clientId: mcpAppClientId
          openIdIssuer: '${environment().authentication.loginEndpoint}${tenant().tenantId}/v2.0'
        }
        validation: {
          allowedAudiences: ['api://${mcpAppClientId}', mcpAppClientId]
          defaultAuthorizationPolicy: { allowedApplications: [apimIdentityClientId] }
        }
      }
    }
  }
}

// Optional: the orchestrator as a scheduled job that advances any case not waiting for a person.
resource orchestrator 'Microsoft.App/jobs@2024-03-01' = if (deployOrchestrator) {
  name: 'caj-orch-${token}'
  location: location
  tags: union(tags, { 'azd-service-name': 'orchestrator' })
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${orchestratorIdentityId}': {} } }
  properties: {
    environmentId: env.id
    configuration: {
      triggerType: 'Schedule'
      scheduleTriggerConfig: { cronExpression: '*/5 * * * *', parallelism: 1, replicaCompletionCount: 1 }
      replicaTimeout: 1800
      replicaRetryLimit: 0
      registries: [{ server: registry.properties.loginServer, identity: orchestratorIdentityId }]
      secrets: [{ name: 'appinsights', value: appInsightsConnectionString }]
    }
    template: {
      containers: [{
        name: 'orchestrator'
        image: empty(orchestratorImage) ? placeholderImage : orchestratorImage
        command: ['python', '-m', 'onboarding', 'worker', '--store', 'cosmos']
        resources: { cpu: json('0.5'), memory: '1Gi' }
        env: [
          { name: 'AZURE_CLIENT_ID', value: orchestratorIdentityClientId }
          { name: 'FOUNDRY_PROJECT_ENDPOINT', value: foundryProjectEndpoint }
          { name: 'COSMOS_ENDPOINT', value: cosmosEndpoint }
          { name: 'APPLICATIONINSIGHTS_CONNECTION_STRING', secretRef: 'appinsights' }
        ]
      }]
    }
  }
}

output mcpFqdn string = mcp.properties.configuration.ingress.fqdn
output registryName string = registry.name
output registryLoginServer string = registry.properties.loginServer
