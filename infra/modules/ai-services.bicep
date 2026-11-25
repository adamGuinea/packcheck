// Azure AI Services (Foundry) resource with a Foundry project and the chat and embedding
// model deployments. Standard / GlobalStandard deployments are charged per token, so idle
// ones cost nothing. The project is what the Foundry portal (ai.azure.com) works in; the API
// calls the account's endpoint directly.

param name string
param location string
param tags object

@description('Each item: { name, model, version, sku, capacity, format? } where capacity is thousands of tokens per minute and format is the provider (default OpenAI; xAI, Cohere, ...).')
param deployments array

param developerPrincipalId string
param developerPrincipalType string

@description('Foundry project name. The default matches what the portal names the first project.')
param projectName string = '${take(name, 24)}-project'

var cognitiveServicesOpenAiUser = '5e0bd9bd-7b93-4f28-af87-19fc36ad61bd'
var cognitiveServicesUser = 'a97b65f3-24c7-4388-baec-2e87135dc908'

resource account 'Microsoft.CognitiveServices/accounts@2026-09-01' = {
  name: name
  location: location
  tags: tags
  kind: 'AIServices'
  sku: {
    name: 'S0'
  }
  identity: {
    type: 'SystemAssigned' // needed for Foundry projects
  }
  properties: {
    customSubDomainName: name // required for Entra ID auth
    disableLocalAuth: true // no keys
    publicNetworkAccess: 'Enabled'
    allowProjectManagement: true
  }
}

resource project 'Microsoft.CognitiveServices/accounts/projects@2026-09-01' = {
  parent: account
  name: projectName
  location: location
  tags: tags
  identity: {
    type: 'SystemAssigned'
  }
  properties: {}
}

// One at a time: parallel deployments on one account conflict.
@batchSize(1)
resource modelDeployments 'Microsoft.CognitiveServices/accounts/deployments@2026-09-01' = [
  for d in deployments: {
    parent: account
    name: d.name
    sku: {
      name: d.sku
      capacity: d.capacity
    }
    properties: {
      model: {
        format: d.?format ?? 'OpenAI'
        name: d.model
        version: d.version
      }
      versionUpgradeOption: 'NoAutoUpgrade' // the evaluation pins the model version
    }
  }
]

resource developerRoles 'Microsoft.Authorization/roleAssignments@2022-04-01' = [
  for role in [cognitiveServicesOpenAiUser, cognitiveServicesUser]: if (!empty(developerPrincipalId)) {
    name: guid(account.id, developerPrincipalId, role)
    scope: account
    properties: {
      principalId: developerPrincipalId
      principalType: developerPrincipalType
      roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', role)
    }
  }
]

output openAiEndpoint string = 'https://${account.properties.customSubDomainName}.openai.azure.com/'
output projectEndpoint string = project.properties.endpoints['AI Foundry API']
output deploymentNames array = [for (d, i) in deployments: modelDeployments[i].name]
