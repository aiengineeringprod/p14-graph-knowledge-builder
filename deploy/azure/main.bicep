// Skeleton for the Azure footprint: Container Apps (API and UI), PostgreSQL Flexible Server with pgvector,
// Azure OpenAI (chat and embeddings) and a user-assigned managed identity. NOT compiled or deployed in this
// verification: no Azure CLI or Bicep toolchain was run. Review every resource before use.
@description('Short name used for resource naming.')
param appName string = 'p14-graph'

@description('Azure region.')
param location string = resourceGroup().location

@description('Azure OpenAI account name (must be globally unique).')
param openAiName string = '${appName}-aoai'

resource identity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: '${appName}-id'
  location: location
}

resource openAi 'Microsoft.CognitiveServices/accounts@2024-10-01' = {
  name: openAiName
  location: location
  kind: 'OpenAI'
  sku: { name: 'S0' }
  identity: { type: 'SystemAssigned' }
  properties: {
    customSubDomainName: openAiName
    disableLocalAuth: true
    publicNetworkAccess: 'Enabled'
  }
}

resource chatDeployment 'Microsoft.CognitiveServices/accounts/deployments@2024-10-01' = {
  parent: openAi
  name: 'chat'
  sku: { name: 'Standard', capacity: 10 }
  properties: {
    model: { format: 'OpenAI', name: 'gpt-4o-mini', version: '2024-07-18' }
  }
}

resource embeddingDeployment 'Microsoft.CognitiveServices/accounts/deployments@2024-10-01' = {
  parent: openAi
  name: 'embeddings'
  dependsOn: [ chatDeployment ]
  sku: { name: 'Standard', capacity: 10 }
  properties: {
    model: { format: 'OpenAI', name: 'text-embedding-3-small', version: '1' }
  }
}

output openAiEndpoint string = openAi.properties.endpoint
output identityClientId string = identity.properties.clientId
