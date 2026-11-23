// Azure AI Services (Foundry) resource with the chat and embedding model deployments.
// Standard / GlobalStandard deployments are charged per token, so idle ones cost nothing.

param name string
param location string
param tags object

@description('Each item: { name, model, version, sku, capacity } where capacity is thousands of tokens per minute.')
param deployments array

param developerPrincipalId string
param developerPrincipalType string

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
  properties: {
    customSubDomainName: name // required for Entra ID auth
    disableLocalAuth: true // no keys
    publicNetworkAccess: 'Enabled'
  }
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
        format: 'OpenAI'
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
output deploymentNames array = [for (d, i) in deployments: modelDeployments[i].name]
