// PackCheck core resources (#3). Deploy into an existing resource group:
//
//   az deployment group create --resource-group rg-packcheck-demo \
//     --parameters infra/demo.bicepparam
//
// Everything uses Entra ID (no keys): local development signs in with
// `az login`, and the developer principal below gets data-plane roles.

targetScope = 'resourceGroup'

@description('Short environment name, used in resource names and tags.')
param environmentName string

@description('Azure region for every resource.')
param location string = resourceGroup().location

@description('Object ID of the person (or group) who develops locally. Gets data-plane roles on every resource. Leave empty to skip.')
param developerPrincipalId string = ''

@description('principalType of developerPrincipalId.')
@allowed(['User', 'Group', 'ServicePrincipal'])
param developerPrincipalType string = 'User'

@description('AI Search tier. free: 1 per subscription, no semantic ranker, 50 MB. basic: supports semantic ranker, about USD 75 a month.')
@allowed(['free', 'basic'])
param searchSku string = 'free'

@description('Semantic ranker plan. Must be disabled on the free tier.')
@allowed(['disabled', 'free', 'standard'])
param semanticSearch string = 'disabled'

@description('Model deployments on the AI Services (Foundry) resource. Charged per token used, so idle ones cost nothing.')
param modelDeployments array

@description('Set false to create the AI Services resource without model deployments, e.g. while Azure blocks OpenAI deployments on a new subscription (error 715-123420).')
param deployModels bool = true

@description('Blob container for the supplier document pack.')
param packContainerName string = 'pack'

var suffix = uniqueString(resourceGroup().id)
var tags = {
  project: 'packcheck'
  environment: environmentName
}

module storage 'modules/storage.bicep' = {
  name: 'storage'
  params: {
    name: 'stpackcheck${suffix}'
    location: location
    tags: tags
    containerName: packContainerName
    developerPrincipalId: developerPrincipalId
    developerPrincipalType: developerPrincipalType
  }
}

module documentIntelligence 'modules/document-intelligence.bicep' = {
  name: 'document-intelligence'
  params: {
    name: 'di-packcheck-${suffix}'
    location: location
    tags: tags
    developerPrincipalId: developerPrincipalId
    developerPrincipalType: developerPrincipalType
  }
}

module search 'modules/search.bicep' = {
  name: 'search'
  params: {
    name: 'srch-packcheck-${suffix}'
    location: location
    tags: tags
    sku: searchSku
    semanticSearch: semanticSearch
    developerPrincipalId: developerPrincipalId
    developerPrincipalType: developerPrincipalType
  }
}

module ai 'modules/ai-services.bicep' = {
  name: 'ai-services'
  params: {
    name: 'ai-packcheck-${suffix}'
    location: location
    tags: tags
    deployments: deployModels ? modelDeployments : []
    developerPrincipalId: developerPrincipalId
    developerPrincipalType: developerPrincipalType
  }
}

// Named to match .env.example, so they can be copied straight across.
output AZURE_STORAGE_ACCOUNT_URL string = storage.outputs.blobEndpoint
output AZURE_STORAGE_CONTAINER string = packContainerName
output AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT string = documentIntelligence.outputs.endpoint
output AZURE_SEARCH_ENDPOINT string = search.outputs.endpoint
output AZURE_OPENAI_ENDPOINT string = ai.outputs.openAiEndpoint
output AZURE_OPENAI_DEPLOYMENTS array = ai.outputs.deploymentNames
